import pytest
from backend.evidence import citation_evidence


def sample():
    return {'number':1,'text':'Education develops culture.', 'graph':{
        'nodes':[{'id':'a','name':'Education'},{'id':'b','name':'culture'},{'id':'c','name':'unrelated'}],
        'edges':[{'id':'r','source':'a','target':'b','relation':'DEVELOPS','quote':'Education develops culture.'}]}}


def test_citation_graph_only_contains_selected_source_facts():
    result=citation_evidence(sample(), [{'citation_id':1,'quote':'Education develops culture.',
        'entity_ids':[],'relationship_ids':['r']}])
    assert {n['id'] for n in result['graph']['nodes']} == {'a','b'}
    assert len(result['graph']['edges']) == 1
    assert result['support_quote'] == 'Education develops culture.'


def test_missing_fact_selection_does_not_show_entire_source_graph():
    result=citation_evidence(sample(), [])
    assert result['graph']=={'nodes':[],'edges':[]}


def test_citation_cannot_invent_quotes_or_use_other_source_relations():
    for support in [dict(citation_id=1,quote='invented',entity_ids=[],relationship_ids=[]),
                    dict(citation_id=1,quote='Education develops culture.',entity_ids=[],relationship_ids=['other'])]:
        with pytest.raises(ValueError):
            citation_evidence(sample(),[support])
