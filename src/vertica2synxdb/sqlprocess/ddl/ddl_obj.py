"""DDL object base, ported from migrate/schema/ddl/DDLObj.java.

Holds the raw statement and the JobContext. ``parse`` records the statement
(subclasses override to extract fields); ``convert`` renders the target SQL
(the base returns the statement verbatim). ``convert`` is the single render
contract for every subclass.
"""


class DDLObj:
    def __init__(self, ctx):
        self.ctx = ctx
        self.stmt = None

    def parse(self, stmt):
        """Record the statement. Subclasses override to extract fields."""
        self.stmt = stmt

    def convert(self):
        """Render target SQL. Base passes the statement through unchanged."""
        return self.stmt
