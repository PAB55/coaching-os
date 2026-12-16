import pytest
from owner_priorities import priorities


def facts(**changes):
    return dict(pending_refunds=0, followups=0, ending=0, owner_tasks=0,
                queued=0, draft_campaigns=0, open_leads=0, result=0) | changes


def test_priority_precedence_and_truncation():
    rows, total = priorities(facts(pending_refunds=9900, followups=2, ending=1,
                                  owner_tasks=3, queued=4, result=-20))
    assert [r['key'] for r in rows] == ['refunds', 'followups', 'renewals']
    assert total == 6
    assert '$99.00' in rows[0]['evidence']


def test_no_duplicate_pipeline_signal():
    rows, total = priorities(facts(open_leads=5, followups=2))
    assert total == 1 and rows[0]['key'] == 'followups'


def test_pipeline_and_negative_result():
    rows, total = priorities(facts(open_leads=4, result=-1))
    assert [r['key'] for r in rows] == ['pipeline', 'costs']
    assert total == 2


def test_no_signals():
    rows, total = priorities(facts())
    assert total == 1 and rows[0]['key'] == 'baseline'


def test_read_only_and_internal_links():
    data = facts(ending=1, queued=2, owner_tasks=1)
    before = data.copy()
    rows, _ = priorities(data, limit=8)
    assert data == before
    assert all(r['url'].startswith('/') and not r['url'].startswith('//') for r in rows)
    assert 'respect cancellation' in rows[0]['action']


@pytest.mark.parametrize('limit', [0, 9, True, '3'])
def test_invalid_limit(limit):
    with pytest.raises(ValueError):
        priorities(facts(), limit)
