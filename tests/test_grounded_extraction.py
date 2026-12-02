import pytest
from backend.llm import Ollama, GroundedExtraction, source_sentences, resolve_grounded


def test_congress_is_not_an_organization_and_doctrine_is_not_a_person():
    from backend.llm import resolve_mentions
    for name, kind in [('Ch\u1ee7 ngh\u0129a x\u00e3 h\u1ed9i', 'PERSON'),
                       ('\u0110\u1ea1i h\u1ed9i XI', 'ORGANIZATION')]:
        with pytest.raises(ValueError):
            resolve_mentions({'entities':[{'name':name,'type':kind}]}, name)


def test_derivation_sentence_does_not_allow_includes_relationship():
    from backend.llm import explicit_relation_types
    text = 'T\u01b0 t\u01b0\u1edfng l\u00e0 k\u1ebft qu\u1ea3 c\u1ee7a s\u1ef1 v\u1eadn d\u1ee5ng v\u00e0 ph\u00e1t tri\u1ec3n ch\u1ee7 ngh\u0129a M\u00e1c.'
    assert explicit_relation_types(text) == {'BASED_ON'}


def source():
    return 'Education develops culture. Independence requires solidarity.'


def test_repeated_invalid_mention_does_not_discard_valid_mentions():
    class Mixed(Ollama):
        def generate(self, system, prompt, schema, max_tokens=1200):
            return {'entities':[{'name':'Education','type':'CONCEPT'},
                                {'name':'invented','type':'CONCEPT'}]}
    result = Mixed().extract(source())
    assert [e['name'] for e in result['entities']] == ['Education']
    assert result['relationships'] == []


def test_generation_errors_remain_clear_after_retries():
    class Broken(Ollama):
        def generate(self, *args, **kwargs):
            raise ValueError('Model output exceeded token budget')
    with pytest.raises(ValueError, match='token budget'):
        Broken().extract(source())


def test_evidence_is_resolved_from_original_sentence_not_generated_text():
    sentences = source_sentences(source())
    data = {'entities': [{'name':'Education','type':'CONCEPT','sentence_id':0},
                         {'name':'culture','type':'CONCEPT','sentence_id':0}],
            'relationships':[{'source':0,'target':1,'relation':'DEVELOPS','sentence_id':0}]}
    result = resolve_grounded(data, sentences)
    assert result['entities'][0]['evidence'] == 'Education develops culture.'
    assert result['relationships'][0]['evidence'] == 'Education develops culture.'
    assert result['relationships'][0]['target'] == 'culture'


def test_schema_constrains_entity_and_relationship_types():
    schema = GroundedExtraction.model_json_schema()
    assert 'CONCEPT' in schema['$defs']['GroundedEntity']['properties']['type']['enum']
    assert 'AIDS_AT' not in schema['$defs']['GroundedRelationship']['properties']['relation']['enum']
    with pytest.raises(ValueError):
        GroundedExtraction.model_validate({'entities':[{'name':'x','type':'BAD','sentence_id':0}], 'relationships':[]})


def test_invented_name_and_sentence_ids_are_rejected():
    for entity in [{'name':'invented','type':'CONCEPT','sentence_id':0},
                   {'name':'Education','type':'CONCEPT','sentence_id':9}]:
        with pytest.raises(ValueError):
            resolve_grounded({'entities':[entity],'relationships':[]},source_sentences(source()))


def test_unsupported_cross_sentence_relation_is_not_saved():
    data = {'entities':[{'name':'Education','type':'CONCEPT','sentence_id':0},
                        {'name':'solidarity','type':'CONCEPT','sentence_id':1}],
            'relationships':[{'source':0,'target':1,'relation':'REQUIRES','sentence_id':0}]}
    with pytest.raises(ValueError,match='endpoints'):
        resolve_grounded(data, source_sentences(source()))


def test_long_source_quote_is_preserved_and_not_rejected_for_160_character_limit():
    text = 'Education ' + 'develops ' * 30 + 'culture.'
    data = {'entities':[{'name':'Education','type':'CONCEPT','sentence_id':0}], 'relationships':[]}
    assert resolve_grounded(data,source_sentences(text))['entities'][0]['evidence'] == text


def test_extract_retries_with_actual_validation_error_and_reports_final_reason():
    class Invalid(Ollama):
        def __init__(self):
            super().__init__()
            self.prompts=[]
        def generate(self,system,prompt,schema,max_tokens=1200):
            self.prompts.append(prompt)
            return {'entities':[{'name':'invented','type':'CONCEPT','sentence_id':0}], 'relationships':[]}
    model=Invalid()
    with pytest.raises(ValueError,match='invented'):
        model.extract(source())
    assert len(model.prompts) == 2 and 'invented' in model.prompts[1]
