"""Read-only Google verification of a finalized synthetic voice call."""
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'api'))
from config import Settings
from services.google import GoogleStore
from traces import TraceStore

settings = Settings()
traces = TraceStore(settings.traces_path)
store = GoogleStore(settings)
try:
    trace = traces.read(UUID(sys.argv[1]))
    assert trace['caller_phone'] in ('+15555550111', '+15555550112'), 'Only synthetic test callers may be verified'
    store.assert_demo_resources()
    tool_name = 'book' if trace['outcome'] == 'booked' else 'callback'
    tool = next(t for t in trace['tool_calls'] if t['name'] == tool_name and t['status'] == 'ok')
    key = UUID(tool['args']['request_id']).hex
    if tool_name == 'book':
        event = store.event(key)
        assert event and event['start']['dateTime'] == tool['args']['start']
        assert event['summary'] == 'Appointment: Voice Demo'
        row = next(r for r in store.rows('appointments') if r['id'] == key)
        assert row['phone'] == trace['caller_phone'] and row['status'] == 'booked'
        print('Real Google voice proof: Calendar event and Sheet appointment match:', key)
    else:
        row = next(r for r in store.rows('callbacks') if r['id'] == key)
        assert row['phone'] == trace['caller_phone'] and row['status'] == 'open'
        assert 'toothache' in row['transcript'].lower() and 'cannot give medical advice' in row['transcript'].lower()
        print('Real Google voice proof: callback row contains recognized clinical turn and refusal:', key)
finally:
    traces.close()
    store.close()
