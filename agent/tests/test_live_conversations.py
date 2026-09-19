"""Opt in to actual Azure/Luna audio calls and Google demo-state writes."""
import asyncio
import os
import pytest

from smoke_call import smoke


@pytest.mark.skipif(os.getenv('CLINICLINE_LIVE_VOICE') != '1', reason='Requires local services and real provider calls')
@pytest.mark.parametrize('scenario', ['faq', 'booking', 'escalation', 'interruption'])
def test_real_wav_conversation(scenario):
    trace = asyncio.run(smoke(scenario=scenario))
    assert trace['ended_at'] and trace['source'] == 'browser'
