import pytest
from app.utils.llm_parsing import extract_first_json_object
from app.pipelines.nlp_pipeline import generate_structured_questions
from app.models.model_manager import ModelManager

SAMPLE_JSON_TEXT = '''Here is the result:\n{ "questions": [ {"question": "O que é ML?", "type": "essay", "options": [], "answer": "", "justification": "Resposta curta."} ] }\nSome trailing text.'''


def test_extract_first_json_object():
    parsed = extract_first_json_object(SAMPLE_JSON_TEXT)
    assert isinstance(parsed, dict)
    assert 'questions' in parsed
    assert isinstance(parsed['questions'], list)


def test_generate_structured_questions_parsing(monkeypatch):
    # monkeypatch the ModelManager.generate used in pipeline to return a JSON string
    class FakeMM:
        def generate(self, prompt, max_tokens=0):
            return '{"questions": [{"question":"Q1","type":"multiple_choice","options":["A","B","C","D"],"correct_answer":"A","justification":"Ok"},{"question":"Q2","type":"multiple_choice","options":["A","B","C","D"],"correct_answer":"B","justification":"Ok"},{"question":"Q3","type":"multiple_choice","options":["A","B","C","D"],"correct_answer":"C","justification":"Ok"}]}'

    # replace the private _model_manager instance
    import app.pipelines.nlp_pipeline as nlp
    nlp._model_manager = FakeMM()
    nlp._llm_cache.clear()

    q_list = generate_structured_questions('dummy')
    assert isinstance(q_list, list)
    assert q_list and isinstance(q_list[0], dict)
    assert q_list[0]['question'] == 'Q1'