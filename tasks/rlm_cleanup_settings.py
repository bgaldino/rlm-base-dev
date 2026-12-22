"""
Custom CumulusCI task to clean up settings files before deployment.
Removes fields that are not available based on org features and edition.
"""
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Any, Set, Optional

try:
    from cumulusci.tasks.salesforce import BaseSalesforceTask
    from cumulusci.core.exceptions import TaskOptionsError
except ImportError:
    BaseSalesforceTask = object
    TaskOptionsError = Exception


class CleanupSettingsForDev(BaseSalesforceTask):
    """Remove problematic settings fields based on org feature availability.

    Note: Despite the "ForDev" in the class name (legacy), this task runs before
    deployment on all org types (scratch, sandbox, production) to strip settings
    fields that are unsupported in the target org's edition or feature set.
    """
    
    task_options: Dict[str, Dict[str, Any]] = {
        "path": {
            "description": "Path to settings files",
            "required": True
        }
    }
    
    def _run_task(self):
        path = self.options.get("path")
        org_features: Set[str] = set()
        org_config_file: Optional[str] = None

        try:
            if hasattr(self, 'org_config') and self.org_config:
                # Get config file path to read features
                if hasattr(self.org_config, 'config_file'):
                    org_config_file = self.org_config.config_file
                elif hasattr(self.org_config, 'config'):
                    org_config_file = getattr(self.org_config.config, 'config_file', None)
        except AttributeError:
            pass

        # Read features from org definition file
        if org_config_file:
            org_features = self._read_org_features(org_config_file)
            self.logger.info(f"Detected {len(org_features)} features in org definition")
        else:
            # Fallback (scratch orgs only): use ent.json (max feature set) to
            # conservatively preserve settings rather than incorrectly removing
            # supported ones. Non-scratch orgs without a config_file get no
            # feature detection — cleanup proceeds without feature context.
            try:
                if (hasattr(self, 'org_config')
                        and getattr(self.org_config, 'scratch', False)
                        and getattr(self.org_config, 'username', None)):
                    ent_config = Path.cwd() / "orgs" / "ent.json"
                    if ent_config.exists():
                        org_features = self._read_org_features(str(ent_config))
                        self.logger.info(f"Detected {len(org_features)} features from ent.json (scratch org fallback)")
            except Exception as e:
                self.logger.debug(f"Could not use fallback config detection: {e}")
        
        settings_path = Path(path) / "2_settings"
        
        if not settings_path.exists():
            self.logger.warning(f"Settings path does not exist: {settings_path}")
            return
        
        # Clean up EinsteinGpt.settings-meta.xml
        einstein_file = settings_path / "EinsteinGpt.settings-meta.xml"
        if einstein_file.exists():
            self._cleanup_einstein_settings(einstein_file, org_features)
        
        # Clean up Industries.settings-meta.xml
        industries_file = settings_path / "Industries.settings-meta.xml"
        if industries_file.exists():
            self._cleanup_industries_settings(industries_file, org_features)
        
    
    def _read_org_features(self, config_file: str) -> Set[str]:
        """Read features from scratch org definition JSON file."""
        features = set()
        try:
            # Handle both absolute and relative paths
            if not os.path.isabs(config_file):
                # Try relative to project root
                project_root = Path.cwd()
                config_path = project_root / config_file
            else:
                config_path = Path(config_file)
            
            if config_path.exists():
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    features = set(config.get('features', []))
                    self.logger.debug(f"Read {len(features)} features from {config_path}")
            else:
                self.logger.warning(f"Config file not found: {config_path}")
        except Exception as e:
            self.logger.warning(f"Error reading org config file {config_file}: {e}")
        
        return features
    
    def _cleanup_einstein_settings(self, einstein_file: Path, org_features: Set[str]):
        """Clean up EinsteinGpt settings based on feature availability."""
        # AI Provider fields - only available with specific features
        # Note: Even with features enabled, these may not be deployable in all org types
        # So we remove all AI provider fields for safety (they can be configured manually in org)
        fields_to_remove = [
            "enableAIProviderAWSBedrock",
            "enableAIProviderAzureOpenAI", 
            "enableAIProviderGoogleVertex",
            "enableAIProviderOpenAI"
        ]
        
        for field in fields_to_remove:
            self._remove_element_from_xml(einstein_file, field)
            self.logger.debug(f"Removed {field} (AI provider fields not deployable via metadata)")
    
    def _cleanup_industries_settings(self, industries_file: Path, org_features: Set[str]):
        """Clean up Industries settings based on feature availability."""
        # Map settings fields to required features
        fields_to_check = {
            # CLM-related fields — accept both current and legacy Spring '25 feature key
            "enableContractSearchPref": {"ContractsAI", "ContractsAIClauseDesigner"},
            "enableContractsAIPref": {"ContractsAI", "ContractsAIClauseDesigner"},
            # Analytics/Scoring fields
            "enableScoringFrameworkOrgPref": "RevenueIntelligence",  # Requires AIAcceleratorPsl (RevenueIntelligence)
            "enableScoringFrameworkCRMAPref": "RevenueIntelligence",  # Requires AIAcceleratorPsl (RevenueIntelligence)
            # AI/Intelligence fields
            "enableAIAccelerator": "RevenueIntelligence",  # May require RevenueIntelligence
            # Information library
            "enableInformationLibrary": "InsightsPlatform",  # Requires InsightsPlatform
        }
        
        for field, required_feature in fields_to_check.items():
            accepted = required_feature if isinstance(required_feature, set) else {required_feature}
            if not accepted & org_features:
                self._remove_element_from_xml(industries_file, field)
            else:
                matched = accepted & org_features
                self.logger.debug(f"Keeping {field} - {matched} feature enabled")
    
    def _remove_element_from_xml(self, xml_file: Path, element_name: str):
        """Remove a specific element from an XML file."""
        try:
            tree = ET.parse(xml_file)
            root = tree.getroot()
            
            element_to_remove = None
            for child in root:
                if child.tag.endswith(element_name) or child.tag.split('}')[-1] == element_name:
                    element_to_remove = child
                    break
            
            if element_to_remove is not None:
                root.remove(element_to_remove)
                # Preserve default namespace format
                ET.register_namespace('', 'http://soap.sforce.com/2006/04/metadata')
                tree.write(xml_file, encoding='utf-8', xml_declaration=True, default_namespace='http://soap.sforce.com/2006/04/metadata')
                self.logger.info(f"Removed {element_name} from {xml_file.name}")
            else:
                self.logger.debug(f"Element {element_name} not found in {xml_file.name}")
                       
        except Exception as e:
            self.logger.warning(f"Error processing {xml_file}: {e}")
