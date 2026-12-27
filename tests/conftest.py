"""Every suite that pytest runs, here and in the folders below, is stopped from reaching an org."""
from _harness import guard_org_access

guard_org_access()
