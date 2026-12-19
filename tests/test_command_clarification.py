"""Clarification is one fresh, scoped target choice, never an approval or replay."""
import asyncio
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.runtime_fixtures import sent_call, patch_readers
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.core import Context, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp import agent_chat, tool_dispatch, voice_agent
from custom_components.phoenix_mcp.catalog_text import load_catalogs, panel_catalog, voice_text
from custom_components.phoenix_mcp.locales import SHIPPED_LOCALES
from custom_components.phoenix_mcp.tools import service as service_tools
from custom_components.phoenix_mcp.routing import clarification_store, command_clarification as cc
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.routing.command_plan import _capture_plan
from custom_components.phoenix_mcp.routing.plan_currency import plan_is_current
from custom_components.phoenix_mcp.routing.command_routing import async_evaluate_command
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.routing.routing_tables import COMMAND_CLARIFICATION_LIMIT
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree


@pytest.fixture
async def ambiguous_home(hass, access_key_store, immediate_command_observation):
    access_key, _ = await access_key_store.async_create_access_key('clarification', 'test', rate_limit_requests=0)
    access_key.permissions = PermissionTree(domains={'light': PermissionNode(state='GREEN')})
    access_key.cap_physical_control = 'allow'
    data = PhoenixData(store=access_key_store, audit=AuditLog(), rate_limiter=RateLimiter())
    hass.data[DOMAIN] = data
    await access_key_store.async_patch_settings(voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id='p', voice_agent_model='m', voice_agent_routing_mode='local',
        agentcli_routing_mode='local', command_routing_timeout_ms=5000)
    ids = []
    for index in range(2):
        entry = er.async_get(hass).async_get_or_create('light', 'test', str(index), original_name=f'Lamp {index}')
        er.async_get(hass).async_update_entity(entry.entity_id, aliases={'Desk lamp'})
        hass.states.async_set(entry.entity_id, 'off', {'friendly_name': f'Lamp {index}', 'supported_color_modes': ['brightness']})
        ids.append(entry.entity_id)
    assert await async_setup_component(hass, 'homeassistant', {})
    assert await async_setup_component(hass, 'conversation', {})
    return SimpleNamespace(data=data, access_key=access_key, ids=sorted(ids))


def _service_call_contexts(hass):
    """The context of every service call Core runs from now on, in order."""
    contexts = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, callback(lambda event: contexts.append(event.context)))
    return contexts


def test_memory_is_one_use_bounded_expiring_and_binding_specific():
    memory = clarification_store.CommandClarifications()
    request = {'sentence': 'private utterance', 'choices': {}}
    with patch.object(clarification_store, 'monotonic', return_value=1):
        memory.remember('c', 'authority', request)
        request['sentence'] = 'changed'
        assert memory.consume('other', 'authority') is None
        assert memory.consume('c', 'authority')['sentence'] == 'private utterance'
        assert memory.consume('c', 'authority') is None
        memory.remember('c', 'old', request)
        assert memory.consume('c', 'new') == {'_expired': True}
        for index in range(COMMAND_CLARIFICATION_LIMIT + 1):
            memory.remember(index, 'binding', request)
        assert len(memory._entries) == COMMAND_CLARIFICATION_LIMIT
        assert memory.consume(0, 'binding') is None
    with patch.object(clarification_store, 'monotonic', return_value=1000):
        assert memory.consume(1, 'binding') == {'_expired': True}
    assert 'private utterance' not in repr(memory)


async def test_no_clarification_details_in_default_preview(hass, ambiguous_home):
    h = ambiguous_home
    result = await async_evaluate_command(hass, h.data, h.access_key, 'turn on the desk lamp')
    assert result['reason'] == 'no_target' and '_clarification' not in result


@pytest.mark.parametrize('answer', ['1', 'light.test_0', '2', 'one', 'two'])
async def test_number_and_exact_id_recheck_original_request(hass, ambiguous_home, answer):
    h = ambiguous_home
    result = await async_evaluate_command(hass, h.data, h.access_key, 'turn on the desk lamp', clarify=True)
    assert '_clarification' in result, result
    request = result['_clarification']
    selected, reply = await cc.async_clarification_reply(hass, h.data, h.access_key, request, answer, 'en', ingress='voice')
    assert reply is None and selected is not None
    assert selected['entity_ids'] == [h.ids[1 if answer in ('2', 'two') else 0]]
    plan = _capture_plan(hass, h.data, h.access_key, selected)
    assert plan_is_current(plan, hass, h.data, h.access_key)


@pytest.mark.parametrize('change', ['alias', 'scope', 'new_competitor', 'unavailable', 'custom'])
async def test_changed_choices_never_select_from_old_list(hass, ambiguous_home, change):
    h = ambiguous_home
    request = (await async_evaluate_command(hass, h.data, h.access_key, 'turn on the desk lamp', clarify=True))['_clarification']
    if change == 'alias': er.async_get(hass).async_update_entity(h.ids[1], aliases={'Other'})
    if change == 'scope': h.access_key.permissions.entities[h.ids[1]] = PermissionNode(state='YELLOW')
    if change == 'new_competitor':
        entry = er.async_get(hass).async_get_or_create('light', 'test', 'third', original_name='Desk lamp')
        hass.states.async_set(entry.entity_id, 'off', {'friendly_name': 'Desk lamp'})
    if change == 'unavailable': hass.states.async_set(h.ids[1], 'unavailable')
    if change == 'custom':
        from custom_components.phoenix_mcp.routing.intent_recognition import async_recognize
        recognized = await async_recognize(hass, request['sentence'], 'en', strict=True)
        recognized.intent_metadata = {'hass_custom_sentence': True}
        context = patch('custom_components.phoenix_mcp.routing.command_routing.async_recognize', AsyncMock(return_value=recognized))
    else:
        context = nullcontext()
    with context:
        selected, reply = await cc.async_clarification_reply(hass, h.data, h.access_key, request, '1', 'en', ingress='voice')
    assert selected is None and reply == voice_text('en', 'local_clarification_expired')


@pytest.mark.parametrize('answer,expected', [('cancel', 'Cancelled.'), ('取消', 'Cancelled.'),
    ('1 and turn off everything', None), ('maybe the first', None), ('turn off the lamp 0', None)])
async def test_cancel_and_unrecognized_reply_consume_no_action(hass, ambiguous_home, answer, expected):
    h = ambiguous_home
    request = (await async_evaluate_command(hass, h.data, h.access_key, 'turn on the desk lamp', clarify=True))['_clarification']
    proposal, reply = await cc.async_clarification_reply(hass, h.data, h.access_key, request, answer, 'en', ingress='voice')
    assert proposal is None and reply == expected


@pytest.mark.parametrize('language', sorted(SHIPPED_LOCALES))
def test_the_cancel_word_each_prompt_names_cancels(language):
    """The spoken prompt tells the user which word cancels, so that word must be accepted."""
    load_catalogs()
    word = panel_catalog(language)['common.cancel']
    prompt = voice_text(language, 'local_clarification', choices='1. light.a')
    assert word.casefold() in prompt.casefold()
    assert cc.is_clarification_cancel(word) and cc.is_clarification_cancel(f'{word.lower()}.')


def test_danish_cancel_is_accepted_without_its_accent():
    assert cc.is_clarification_cancel('Annuller.')


@pytest.mark.parametrize('change', ['new_competitor', 'alias', 'scope'])
async def test_competitor_changes_invalidate_captured_choice_plan(hass, ambiguous_home, change):
    h = ambiguous_home
    request = (await async_evaluate_command(hass, h.data, h.access_key, 'turn on the desk lamp', clarify=True))['_clarification']
    proposal, _ = await cc.async_clarification_reply(hass, h.data, h.access_key, request, '1', 'en', ingress='voice')
    plan = _capture_plan(hass, h.data, h.access_key, proposal)
    if change == 'new_competitor':
        entry = er.async_get(hass).async_get_or_create('light', 'test', 'third', original_name='Desk lamp')
        hass.states.async_set(entry.entity_id, 'off', {'friendly_name': 'Desk lamp'})
    elif change == 'alias': er.async_get(hass).async_update_entity(h.ids[1], aliases={'Other'})
    else: h.access_key.permissions.entities[h.ids[1]] = PermissionNode(state='YELLOW')
    assert not plan_is_current(plan, hass, h.data, h.access_key)


@pytest.mark.parametrize('ingress', ['voice', 'chat'])
@pytest.mark.parametrize('confirm', [False, True, 'stale'])
async def test_two_turn_choice_runs_existing_dispatch_and_approval(hass, ambiguous_home, service_calls, ingress, confirm):
    h = ambiguous_home
    if confirm:
        await h.data.rules.async_set(hass, 'entities', h.ids[0], 'confirm')
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model='m')
    provider = MagicMock()
    messages = []
    async def turn(sentence):
        if ingress == 'voice':
            return await voice_agent.async_voice_answer(hass, h.data, sentence, language='en', conversation_id='c')
        messages.append({'role': 'user', 'content': sentence})
        await agent_chat.async_run_agent_turn(hass=hass, data=h.data, access_key=h.access_key, provider=provider,
            session=None, messages=messages, options={}, client_ip='agentcli', base_url='http://test',
            emit=AsyncMock(), cancel=asyncio.Event(), routing_language='en')
        return messages[-1]['content']
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider) as build,
          patch.object(service_tools, 'unsupported_secondary_targets', AsyncMock(return_value=[]))):
        prompt = await turn('turn on the desk lamp')
        assert 'Which target' in prompt and all(eid in prompt for eid in h.ids)
        assert service_calls == []
        reply = await turn('1')
        if confirm:
            assert 'needs approval' in reply
            assert service_calls == []
            record, = h.data.store.get_pending_approvals()
            if confirm == 'stale':
                er.async_get(hass).async_update_entity(h.ids[1], aliases={'Changed competitor'})
            _, outcome, _ = await tool_dispatch.async_execute_approved_tool(record['tool_name'], record['args'], h.access_key, hass, h.data)
            assert outcome == ('denied' if confirm == 'stale' else 'allowed')
        if confirm == 'stale':
            assert service_calls == []
        else:
            assert service_calls == [sent_call('light', 'turn_on', {'entity_id': [h.ids[0]]})]
        build.assert_not_called()
        provider.stream_turn.assert_not_called()
    assert not h.data.command_routing.clarifications._entries
    stats = h.data.routing_statistics.summary()[ingress]
    assert stats['outcomes']['decision'] == 0
    assert stats['outcomes']['local'] == (0 if confirm else 1)
    assert sum(stats['outcomes'].values()) == 1 and stats['outcomes']['failed'] == 0
    assert stats['provider_turns'] == 0


@pytest.mark.parametrize('ingress', ['voice', 'chat'])
async def test_cancelled_choice_is_counted_without_a_model_or_action(hass, ambiguous_home, service_calls, ingress):
    h = ambiguous_home
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model='m')
    provider = MagicMock()
    messages = []
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider) as build):
        for sentence in ('turn on the desk lamp', 'cancel'):
            if ingress == 'voice':
                await voice_agent.async_voice_answer(hass, h.data, sentence, language='en', conversation_id='cancel-test')
            else:
                messages.append({'role': 'user', 'content': sentence})
                await agent_chat.async_run_agent_turn(hass=hass, data=h.data, access_key=h.access_key, provider=provider,
                    session=None, messages=messages, options={}, client_ip='agentcli', base_url='http://test',
                    emit=AsyncMock(), cancel=asyncio.Event(), routing_language='en')
        assert service_calls == []
        build.assert_not_called()
        provider.stream_turn.assert_not_called()
    stats = h.data.routing_statistics.summary()[ingress]
    # The question itself has no outcome; only the reply to it does.
    assert stats['outcomes']['cancelled'] == 1 and stats['outcomes']['failed'] == 0
    assert stats['outcomes']['local'] == stats['outcomes']['decision'] == stats['provider_turns'] == 0


async def test_voice_choice_belongs_to_the_user_who_asked(hass, ambiguous_home, service_calls, hass_admin_user):
    """Another HA user replying in the same client-chosen conversation neither runs nor spends the choice."""
    h = ambiguous_home
    other = await hass.auth.async_create_user('Other admin', group_ids=['system-admin'])
    contexts = _service_call_contexts(hass)
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model='m')
    provider_turn = AsyncMock(return_value='Provider answer')
    async def say(text, user):
        return await voice_agent.async_voice_answer(hass, h.data, text, language='en', conversation_id='chosen-by-client',
                                                    context=Context(user_id=user.id))
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=MagicMock()),
          patch("custom_components.phoenix_mcp.voice_agent.async_run_voice_turn", provider_turn),
          patch.object(service_tools, 'unsupported_secondary_targets', AsyncMock(return_value=[]))):
        assert 'Which target' in await say('turn on the desk lamp', hass_admin_user)
        assert await say('1', other) == 'Provider answer'
        assert service_calls == []
        await say('1', hass_admin_user)
    assert service_calls == [sent_call('light', 'turn_on', {'entity_id': [h.ids[0]]})]
    call_context, = contexts
    assert call_context.user_id == hass_admin_user.id


async def _process(hass, data, text, conversation_id='listen'):
    agent = voice_agent.PhoenixConversationAgent(hass, data)
    return await agent.async_process(SimpleNamespace(text=text, language='en', conversation_id=conversation_id,
                                                     satellite_id='sat-1', device_id=None, context=Context()))


async def test_a_target_question_keeps_the_satellite_listening_and_the_answer_ends_it(hass, ambiguous_home, service_calls):
    """The flag is structural: the question keeps listening whatever its punctuation, the action ends it."""
    h = ambiguous_home
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model='m')
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=MagicMock()),
          patch.object(voice_agent, 'clarification_prompt', return_value='Say one: 1 or 2.'),
          patch.object(service_tools, 'unsupported_secondary_targets', AsyncMock(return_value=[]))):
        question = await _process(hass, h.data, 'turn on the desk lamp')
        assert question.response.speech['plain']['speech'] == 'Say one: 1 or 2.'
        assert question.continue_conversation is True
        done = await _process(hass, h.data, '1')
    assert done.continue_conversation is False
    assert service_calls == [sent_call('light', 'turn_on', {'entity_id': [h.ids[0]]})]


@pytest.mark.parametrize(('reply', 'listens'), [
    ('Which room do you mean?', True),
    ('Ποιο δωμάτιο εννοείς;', True),
    ('你指的是哪个房间？', True),
    ('The kitchen light is on.', False),
    ('It needs approval. I queued it.', False),
    ('', False),
])
async def test_a_model_reply_follows_core_question_rule(hass, ambiguous_home, reply, listens):
    """Home Assistant's own LLM agents keep listening on these endings; Phoenix's model replies match them."""
    h = ambiguous_home
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model='m')
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=MagicMock()),
          patch("custom_components.phoenix_mcp.voice_agent.async_run_voice_turn", AsyncMock(return_value=reply))):
        result = await _process(hass, h.data, 'what is the weather like')
    assert result.continue_conversation is listens


async def test_a_fixed_sentence_ending_in_a_question_mark_does_not_keep_listening(hass, ambiguous_home):
    """Only the model's own text is read for a question; Phoenix's fixed sentences are not questions to answer."""
    h = ambiguous_home
    await h.data.store.async_patch_settings(voice_agent_enabled=False)
    with patch.object(voice_agent, 'voice_text', return_value='Voice is off?'):
        result = await _process(hass, h.data, 'hello')
    assert result.response.speech['plain']['speech'] == 'Voice is off?'
    assert result.continue_conversation is False
