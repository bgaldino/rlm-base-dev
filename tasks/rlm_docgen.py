"""
CumulusCI tasks for Document Generation post-deploy fixes.

FixDocumentTemplateBinaries
    A guard for a batch deploy seen in or before March 2026 that left templates
    with the wrong binary (cause not isolated; the repo's own RLM_QuoteProposal_1.dt
    was also once wrong); a 264.15.6 deploy keeps each binary.
    This task uploads the repo .dt binary as a new ContentVersion of each
    template's ContentDocument, unless the latest ContentVersion already has the
    same MD5 checksum. After an upload it reads the latest checksum back. It fails
    when no .dt file is found, when a .dt file cannot be matched to a template,
    or when an upload does not read back.

    Run after the templates are deployed, before or after activation.
"""
import base64
import glob
import hashlib
import os
import xml.etree.ElementTree as ET

# Import before CumulusCI: cumulusci's project_config does sys.modules.setdefault("tasks", <synthetic>) and then
# sets tasks.__path__ = [], which empties the repo package's path, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import soql_quote

try:
    from cumulusci.tasks.salesforce import BaseSalesforceApiTask
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
except ImportError:
    BaseSalesforceApiTask = object
    CumulusCIException = Exception
    TaskOptionsError = Exception

METADATA_NS = "http://soap.sforce.com/2006/04/metadata"


class TemplateNotFixed(CumulusCIException):
    """One template's binary could not be uploaded or did not read back."""


class FixDocumentTemplateBinaries(BaseSalesforceApiTask):
    """
    Upload the repo binary for each DocumentTemplate after a batch metadata deploy.

    A guard for a batch deploy seen in or before March 2026 that left templates
    with the wrong binary (cause not isolated; the repo's own
    RLM_QuoteProposal_1.dt was also once wrong). This task reads each .dt file
    from the repo
    and creates a new ContentVersion for the corresponding ContentDocument in
    the DocGen library, unless that document's latest ContentVersion already has
    the .dt file's MD5 checksum (a rerun adds no version).

    A templates_dir that is missing, empty, or holds no .dt file raises
    TaskOptionsError before any org query, since nothing would be checked. A .dt
    file with no readable .dt-meta.xml name, with no ContentDocument of that
    title in the library, or whose upload does not read back with the file's
    checksum, is not fixed. The task processes the remaining files, then raises
    listing each one, so a build never reports success with a template left
    unchecked.

    Must run after the templates are deployed; activation can come before or after.
    """

    task_options = {
        "templates_dir": {
            "description": (
                "Directory containing .dt and .dt-meta.xml files. "
                "Defaults to unpackaged/post_docgen/documentTemplates."
            ),
            "required": False,
            "default": "unpackaged/post_docgen/documentTemplates",
        },
        "library_developer_name": {
            "description": (
                "DeveloperName of the DocGen ContentWorkspace library. "
                "Defaults to DocgenDocumentTemplateLibrary."
            ),
            "required": False,
            "default": "DocgenDocumentTemplateLibrary",
        },
    }

    def _run_task(self):
        templates_dir = self.options.get(
            "templates_dir", "unpackaged/post_docgen/documentTemplates"
        )
        library_dev_name = self.options.get(
            "library_developer_name", "DocgenDocumentTemplateLibrary"
        )

        # Enumerate .dt files — exclude macOS/editor temp files (e.g. ~$...)
        dt_files = sorted(
            f for f in glob.glob(os.path.join(templates_dir, "*.dt"))
            if not os.path.basename(f).startswith("~")
        )
        if not dt_files:
            raise TaskOptionsError(
                f"No .dt files found in '{templates_dir}' (directory missing, empty, or "
                f"holding only temp files); no template binary was checked. "
                f"Check the templates_dir option and the package contents."
            )

        # Find the DocGen library
        result = self.sf.query(
            f"SELECT Id FROM ContentWorkspace "
            f"WHERE DeveloperName = {soql_quote(library_dev_name)} LIMIT 1"
        )
        if not result["records"]:
            raise TaskOptionsError(
                f"ContentWorkspace with DeveloperName '{library_dev_name}' not found. "
                f"Run create_docgen_library first."
            )
        library_id = result["records"][0]["Id"]
        self.logger.info(f"DocGen library: {library_id}")

        uploaded = 0
        unchanged = 0
        unfixed = []
        for dt_path in dt_files:
            meta_path = dt_path + "-meta.xml"
            if not os.path.exists(meta_path):
                self.logger.error(f"No meta.xml for {dt_path}")
                unfixed.append(f"{os.path.basename(dt_path)}: no {os.path.basename(meta_path)}")
                continue

            template_name = self._parse_template_name(meta_path)
            if not template_name:
                self.logger.error(f"Could not read <name> from {meta_path}")
                unfixed.append(f"{os.path.basename(dt_path)}: no <name> in {os.path.basename(meta_path)}")
                continue

            self.logger.info(f"Checking binary for template: {template_name}")

            content_doc_id = self._find_latest_content_doc(library_id, template_name)
            if not content_doc_id:
                self.logger.error(
                    f"No ContentDocument for '{template_name}' in library — "
                    f"deploy may not have run yet, or library name mismatch"
                )
                unfixed.append(
                    f"{os.path.basename(dt_path)}: no ContentDocument titled '{template_name}' in the library"
                )
                continue

            try:
                changed = self._upload_correct_binary(content_doc_id, template_name, dt_path)
            except TemplateNotFixed as exc:
                self.logger.error(str(exc))
                unfixed.append(f"{os.path.basename(dt_path)}: {exc}")
                continue
            if changed:
                uploaded += 1
            else:
                unchanged += 1

        self.logger.info(
            f"{len(dt_files)} .dt files: {uploaded} uploaded, {unchanged} already matched, "
            f"{len(unfixed)} not fixed."
        )
        if unfixed:
            raise CumulusCIException(
                "DocumentTemplate binaries not fixed or not verified for: " + "; ".join(unfixed)
            )

    def _parse_template_name(self, meta_path):
        """Return the <name> value from a .dt-meta.xml file."""
        try:
            tree = ET.parse(meta_path)
            root = tree.getroot()
            # ElementTree includes namespace in tag — try both with and without
            for tag in (f"{{{METADATA_NS}}}name", "name"):
                el = root.find(tag)
                if el is not None and el.text:
                    return el.text.strip()
        except ET.ParseError as e:
            self.logger.error(f"Failed to parse {meta_path}: {e}")
        return None

    def _find_latest_content_doc(self, library_id, template_name):
        """
        Return the ContentDocumentId of the most recently created ContentDocument
        in the DocGen library whose Title matches template_name.
        """
        result = self.sf.query(
            f"SELECT Id, CreatedDate FROM ContentDocument "
            f"WHERE Title = {soql_quote(template_name)} "
            f"AND Id IN ("
            f"  SELECT ContentDocumentId FROM ContentWorkspaceDoc "
            f"  WHERE ContentWorkspaceId = {soql_quote(library_id)}"
            f") "
            f"ORDER BY CreatedDate DESC LIMIT 1"
        )
        records = result.get("records", [])
        if not records:
            return None
        doc_id = records[0]["Id"]
        self.logger.debug(
            f"  ContentDocument {doc_id} (created {records[0]['CreatedDate']})"
        )
        return doc_id

    def _upload_correct_binary(self, content_doc_id, template_name, dt_path):
        """
        Create a new ContentVersion for content_doc_id using the binary from dt_path,
        unless the document's latest ContentVersion already has its MD5 checksum.
        After an upload, read the latest checksum back and raise if it differs.
        The .dt file is a valid DOCX (ZIP) and can be uploaded as-is.
        Return True when a version was created, False when the binary already matched.
        """
        with open(dt_path, "rb") as f:
            raw = f.read()

        md5 = hashlib.md5(raw).hexdigest()  # noqa: S324 -- matches ContentVersion.Checksum, not a security use
        if self._latest_checksum(content_doc_id) == md5:
            self.logger.info(
                f"  {template_name}: latest ContentVersion already matches {os.path.basename(dt_path)}, not uploading"
            )
            return False

        version_data = base64.b64encode(raw).decode("utf-8")
        file_size_kb = len(raw) // 1024

        self.logger.info(
            f"  Uploading {file_size_kb}KB binary for ContentDocument {content_doc_id}"
        )

        response = self.sf.ContentVersion.create(
            {
                "ContentDocumentId": content_doc_id,
                "Title": template_name,
                "PathOnClient": f"{template_name}.docx",
                "VersionData": version_data,
            }
        )

        if not response.get("id"):
            raise TemplateNotFixed(
                f"Failed to create ContentVersion for {template_name}: {response}"
            )
        self.logger.info(
            f"  Created ContentVersion {response['id']} for {template_name}"
        )
        # Read back: the create response does not prove the stored bytes.
        stored = self._latest_checksum(content_doc_id)
        if stored is None:
            raise TemplateNotFixed(
                f"{template_name}: no latest ContentVersion found after upload"
            )
        if stored != md5:
            raise TemplateNotFixed(
                f"{template_name}: latest ContentVersion checksum {stored} after upload "
                f"does not match {os.path.basename(dt_path)} ({md5})"
            )
        return True

    def _latest_checksum(self, content_doc_id):
        """Return the Checksum of the document's latest ContentVersion, or None."""
        records = self.sf.query(
            f"SELECT Checksum FROM ContentVersion "
            f"WHERE ContentDocumentId = {soql_quote(content_doc_id)} AND IsLatest = true LIMIT 1"
        ).get("records", [])
        return records[0].get("Checksum") if records else None


# TODO: PatchDocumentTemplateLogos task — fetch the active BrandingSet logo asset
# (e.g. via ConnectApi or ContentAsset query) and patch the DocumentTemplate
# ContentDocument binary to replace the embedded QuantumBit logo image with the
# org's current brand logo. This cannot be done purely through metadata deploy
# because logo references inside DOCX binaries are embedded image bytes, not
# metadata-resolvable references. Implement as a CCI task that: (1) queries the
# org for the active BrandingSet primary logo ContentAsset, (2) downloads the
# image bytes, (3) unpacks the .dt ZIP, (4) replaces the logo image in
# word/media/, updates the image dimensions in word/document.xml if needed, and
# (5) re-uploads via FixDocumentTemplateBinaries-style ContentVersion creation.
