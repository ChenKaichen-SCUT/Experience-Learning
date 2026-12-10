"""In the native pre-dispatch hook, retain the original message bytes unless dispatch changes."""
def stage(actor,proposal,kind,choice,canon):
    if not choice["replacement_accepted"]:return proposal
    import upstream as off
    a=choice["alternative"]["parsed"];d=canon(a)[1]
    assert d==choice["final_dispatched_action"] and d!=canon(proposal)[1]
    msg=off.scope["HumanMessage"](content="> "+d)
    if kind=="action":actor.prompt_history[-1]=msg
    else:
        assert kind=="thought" and proposal=="N/A"
        actor.prompt_history.append(msg)
    return a
