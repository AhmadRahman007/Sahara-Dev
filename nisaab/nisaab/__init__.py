"""Nisaab wealth-statement assistant."""
def analyse_wealth_statement(statements:list[dict],opening_wealth:dict,documents:list[dict],suggester=None)->dict:
    from .api import analyse_wealth_statement as analyse_owner
    return analyse_owner(statements,opening_wealth,documents,suggester=suggester)
