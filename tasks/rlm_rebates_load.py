"""Load the mfg-rebates plan (Rebate Management) with checks before it and a read-back after it.

The rebate type looks up its calculation job by name. When the org lacks that job, the org refuses the row, but only
after the program, its periods and its member are written, and says no more than "This is a required field"
[Measured: 2026-12-26, 264, an existing rebate type]. So the load stops first and names the job.
"""
# Import before CumulusCI (see tasks/rlm_sfdmu.py).
from tasks.rlm_checked_load import CheckedLoadSFDMUData


class LoadRebatesData(CheckedLoadSFDMUData):
    """`CheckedLoadSFDMUData` for mfg-rebates."""

    WRITTEN = (("Account", ("Name",)), ("RebateProgram", ("Name",)),
               ("RebateProgramPayoutPeriod", ("Name", "RebateProgram.Name")),
               ("RebateProgramMember", ("Account.Name", "RebateProgram.Name")),
               ("ProgramRebateType", ("Name", "RebateProgram.Name")),
               ("ProgramRebateTypeBenefit", ("Name", "ProgramRebateType.Name", "ProgramRebateType.RebateProgram.Name")))
    UNIQUE_NAMES = (("Account", "account"), ("RebateProgram", "rebate program"))
    ATTACHED = "rebate records"
    REQUIRED = (("ProgramRebateType", "CalcObject.DeveloperName", "BatchCalcJobDefinition", "DeveloperName",
                 "calculation job", "Run deploy_post_manufacturing_rebates first."),)
    # tests/cci_tasks/test_rebates.py fails when the plan fills one of these: extend the read-back then.
    NOT_COMPARED = ("RebateProgramMember.ShipToAccount.Name", "ProgramRebateType.UnitOfMeasure.Name",
                    "ProgramRebateTypeBenefit.Product.Name")
