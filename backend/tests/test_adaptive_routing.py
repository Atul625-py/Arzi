"""Adaptive guardrailed routing (v0.5, built at the hackathon on 9 Dec 2026).

Two readers on every complaint: the AI and the keyword rules (free, independent of the AI). When they agree, the
responsibility rules decide and the decision is a list of checks. When they differ, one AI critic call chooses between
the two readings, with a quote from the complaint; it cannot invent a problem type or an office. No key, or
ARZI_CRITIC=off: disagreement goes to the nodal officer. The critic here is a stand-in; no test touches the network."""
from types import SimpleNamespace

from arzi.critic import categories, reading_text, settle
from arzi.lexicon import get_lexicon
from arzi.llm import LLMClient
from arzi.rules_extract import extract_rules
from arzi.schemas import Critique

LEX = get_lexicon()
TEXT = 'Bijli toh aa rahi hai lekin hamari gali ki lights 10 din se band hain, Aliganj'
AI = extract_rules('Aliganj mein gali ki street light 10 din se band hai', LEX)       # stands in for the AI's reading
RULES = extract_rules('Aliganj mein bijli nahi aa rahi', LEX)                          # a keyword reading that differs
LABELS = {'street_lighting': 'Street lighting', 'electricity': 'Electricity'}


class Judge:
    """Stands in for the LLM client's critic call."""

    def __init__(self, answer, available=True, critic='auto'):
        self.answer, self.available, self.calls = answer, available, 0
        self.s = SimpleNamespace(critic=critic)

    def critique(self, text, a, b):
        self.calls += 1
        self.seen = (text, a, b)
        return self.answer


def test_no_critic_when_the_two_readers_agree():
    j = Judge({'choice': 'B', 'reason': '', 'quote': 'x'})
    assert settle(j, TEXT, AI, AI, LABELS)[0] == 'agree' and j.calls == 0


def test_disagreement_goes_to_a_person_without_a_critic():
    assert settle(Judge({}, critic='off'), TEXT, AI, RULES, LABELS)[0] == 'disagree'
    assert settle(Judge({}, available=False), TEXT, AI, RULES, LABELS)[0] == 'disagree'


def test_the_critic_chooses_between_the_two_readings_with_a_quote_from_the_complaint():
    assert categories(AI) == ['street_lighting'] and categories(RULES) == ['electricity']
    j = Judge({'choice': 'A', 'reason': 'electricity works; the street lights are off', 'quote': 'gali ki lights 10 din se band'})
    agreement, x, info = settle(j, TEXT, AI, RULES, LABELS)
    assert agreement == 'critic_ai' and x is AI and info['quote'] == 'gali ki lights 10 din se band'
    assert 'Street lighting' in j.seen[1] and 'Electricity' in j.seen[2]           # both readings were shown
    agreement, x, _ = settle(Judge({'choice': 'B', 'reason': 'r', 'quote': 'Bijli toh aa rahi'}), TEXT, AI, RULES, LABELS)
    assert agreement == 'critic_rules' and x is RULES


def test_a_critic_answer_without_words_from_the_complaint_counts_as_unsure():
    agreement, x, info = settle(Judge({'choice': 'A', 'reason': 'r', 'quote': 'the citizen says the pole fell'}),
                                TEXT, AI, RULES, LABELS)
    assert agreement == 'critic_unsure' and x is AI and info['quote'] == ''
    assert settle(Judge({'choice': 'unsure', 'reason': 'both', 'quote': 'lights'}), TEXT, AI, RULES, LABELS)[0] == 'critic_unsure'


def test_the_critic_call_is_one_structured_request_and_is_cached(tmp_path):
    from arzi.config import Settings
    sent = []

    def parse(model, response_format, messages, **kw):
        sent.append((model, response_format, messages))
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(message=SimpleNamespace(
            parsed=Critique(choice='A', reason='the lights are off', quote='lights 10 din se band')))])
    s = Settings()
    s.cache_dir = tmp_path / 'cache'
    llm = LLMClient(s, client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(parse=parse))))
    a, b = reading_text(AI, LABELS), reading_text(RULES, LABELS)
    assert llm.critique(TEXT, a, b)['choice'] == 'A' and llm.critique(TEXT, a, b)['choice'] == 'A'
    assert len(sent) == 1 and sent[0][1] is Critique                                 # the second answer came from the cache
    assert 'never choose an office' in sent[0][2][0]['content'] and 'Reading B (keyword rules)' in sent[0][2][1]['content']
