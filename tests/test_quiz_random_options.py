import random
from app.pipelines.nlp_pipeline import build_randomized_mc_options, reshuffle_mc_options
from app.core.processor import _normalize_quizzes


def test_build_randomized_mc_options_varies_letter():
    rng = random.Random(42)
    letters = set()
    for _ in range(40):
        opts, ans = build_randomized_mc_options(
            "Trecho fiel do PDF sobre metamodelo EDUCOM.",
            [
                "Distrator um sem apoio no texto.",
                "Distrator dois inconsistente.",
                "Distrator três inventado.",
                "Distrator quatro genérico.",
            ],
            rng=rng,
        )
        assert ans in {"A", "B", "C", "D"}
        assert len(opts) == 4
        # A alternativa correta contém o trecho do PDF
        correct_opt = opts[ord(ans) - ord("A")]
        assert "metamodelo EDUCOM" in correct_opt
        letters.add(ans)
    # Com seed fixa em 40 sorteios, deve haver mais de uma letra de gabarito
    assert len(letters) >= 2


def test_normalize_quizzes_randomizes_not_sequential():
    raw = [
        {"q": f"Pergunta {i}", "a": f"Conteudo correto numero {i} do documento.", "type": "multiple_choice"}
        for i in range(12)
    ]
    quizzes = _normalize_quizzes(raw)
    answers = [q.correct_answer for q in quizzes]
    assert all(a in {"A", "B", "C", "D"} for a in answers)
    # Nao deve ser a sequencia fixa A,B,C,D,A,B,C,D...
    assert answers != ["A", "B", "C", "D", "A", "B", "C", "D", "A", "B", "C", "D"]
    assert len(set(answers)) >= 2


def test_reshuffle_preserves_correct_content():
    opts = [
        "A) resposta certa do PDF",
        "B) errada 1",
        "C) errada 2",
        "D) errada 3",
    ]
    new_opts, ans = reshuffle_mc_options(opts, "A", rng=random.Random(7))
    correct_body = new_opts[ord(ans) - ord("A")]
    assert "resposta certa do PDF" in correct_body
