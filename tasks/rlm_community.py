"""
Deploy an Experience Cloud Network's metadata with the org's own sender address.

Network metadata must carry ``emailSenderAddress`` on an update, and the field cannot
change once the Network exists, so a deploy has to send the org's current value. The repo
stores a placeholder instead of anyone's address. The tasks here read the Network's
``EmailSenderAddress`` from the target org and put it in the deploy package only: no file
in the repo is written, so a deploy that fails leaves the working tree as it was.

Used by the PRM ``rlm`` network (deploy_post_prm) and the Self-Service Billing Portal
(deploy_post_billing_portal). The Payments site needs the running user's username, which
CumulusCI's own ``find_replace`` transform supplies (``inject_username``), so it has no
task here.
"""
import io
import zipfile
from xml.sax.saxutils import escape

# Import repo `tasks.*` before cumulusci: its project_config empties tasks.__path__, so a later `tasks.soql_utils` import fails.
from tasks.soql_utils import option_text, soql_quote
from tasks.rlm_deploy_with_fragments import DeployWithFragments

try:
    from cumulusci.core.exceptions import CumulusCIException, TaskOptionsError
    from cumulusci.core.source_transforms.transforms import SourceTransform
    from cumulusci.tasks.salesforce import Deploy
except ImportError:
    Deploy = object
    SourceTransform = object
    CumulusCIException = RuntimeError
    TaskOptionsError = ValueError

NETWORK_DIR = "networks/"
NETWORK_SUFFIX = ".network"
SENDER_TAG = "emailSenderAddress"


def sender_tag(value):
    return f"<{SENDER_TAG}>{value}</{SENDER_TAG}>"


def network_sender_address(org_config, network_name):
    """The Network's current EmailSenderAddress, read from the org."""
    soql = f"SELECT EmailSenderAddress FROM Network WHERE Name = {soql_quote(network_name)} LIMIT 1"
    records = org_config.salesforce_client.query(soql)["records"]
    if not records:
        raise CumulusCIException(
            f"Network '{network_name}' not found in org. Create the community that owns it "
            "before deploying its metadata (create_partner_central for the PRM 'rlm' network, "
            "create_billing_portal for the 'Billing Portal')."
        )
    address = (records[0].get("EmailSenderAddress") or "").strip()
    if not address:
        raise CumulusCIException(f"Network '{network_name}' has no EmailSenderAddress set.")
    return address


class NetworkSenderTransform(SourceTransform):
    """Replace the placeholder sender address in the package's Network file with the org's."""

    options_model = None
    identifier = "network_sender"

    def __init__(self, network_name, placeholder):
        self.network_name = network_name
        self.placeholder = placeholder

    def process(self, zf, context):
        old = sender_tag(self.placeholder).encode("utf-8")
        holders = [
            name for name in zf.namelist()
            if name.startswith(NETWORK_DIR) and name.endswith(NETWORK_SUFFIX) and zf.read(name).count(old) == 1
        ]
        if len(holders) != 1:
            found = ", ".join(holders) or "none"
            raise CumulusCIException(
                f"Expected one Network file in the deploy package with the placeholder sender "
                f"address '{self.placeholder}' exactly once; found: {found}. The repo file must "
                "keep the placeholder."
            )
        # Read the org only once the package is known to need it.
        new = sender_tag(escape(network_sender_address(context.org_config, self.network_name))).encode("utf-8")
        out = zipfile.ZipFile(io.BytesIO(), "w", zipfile.ZIP_DEFLATED)
        for info in zf.infolist():
            data = zf.read(info.filename)
            if info.filename == holders[0]:
                data = data.replace(old, new)
                context.logger.info(
                    f"Set the sender address of Network '{self.network_name}' in the deploy package "
                    f"({info.filename}); no repo file was changed."
                )
            out.writestr(info, data)
        return out


NETWORK_OPTIONS = {
    "network_name": {
        "description": "Name of the Network record whose EmailSenderAddress the deploy must carry (e.g. rlm).",
        "required": True,
    },
    "placeholder_email": {
        "description": "The placeholder sender address the repo's .network-meta.xml holds (e.g. rlm-network-sender@example.com).",
        "required": True,
    },
}


def with_sender(transforms, options):
    """A new transform list: ``transforms`` plus the sender-address transform ``options`` asks for.

    Never mutates ``transforms``: Deploy.transforms is a class-level list shared by every
    Deploy task in the run when no transforms option is set, so appending would leak this one.
    """
    values = {}
    for name in NETWORK_OPTIONS:
        values[name] = option_text(options.get(name), name, TaskOptionsError)
        if not values[name]:
            raise TaskOptionsError(f"{name} is required")
    return list(transforms) + [NetworkSenderTransform(values["network_name"], values["placeholder_email"])]


class DeployNetworkMetadata(Deploy):
    """Deploy ``path``, sending the org's own sender address in place of the repo's placeholder."""

    task_options = {**getattr(Deploy, "task_options", {}), **NETWORK_OPTIONS}

    def _init_options(self, kwargs):
        super()._init_options(kwargs)
        self.transforms = with_sender(self.transforms, self.options)


class DeployNetworkMetadataWithFragments(DeployWithFragments, DeployNetworkMetadata):
    """``DeployNetworkMetadata`` for a bundle that also splices fragments (see DeployWithFragments).

    The order of the bases matters: DeployWithFragments copies ``self.transforms`` after the
    classes behind it have set theirs, so the sender transform is in the copy it deploys with.
    """

    task_options = {**getattr(DeployWithFragments, "task_options", {}), **NETWORK_OPTIONS}
