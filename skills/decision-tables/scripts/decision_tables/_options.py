"""What the commands share for their options: an org option that takes one org."""
import argparse


class OneOrg(argparse.Action):
    """Refuse a second org, of which argparse would keep the last without a word, and a blank one.

    The message names the option it is on, because ``diff_decision_tables.py`` has two of them. The parsed options carry
    a mark, such as ``_target_org_given``, also in ``vars(args)``.
    """

    def __call__(self, parser, namespace, value, option_string=None):
        name, mark = self.option_strings[0], f"_{self.dest}_given"
        if hasattr(namespace, mark):
            parser.error(f"{name} is given more than once; give it once")
        if not value.strip():
            parser.error(f"{name} is blank, as an unset shell variable gives; name an org")
        setattr(namespace, mark, True)
        setattr(namespace, self.dest, value)
