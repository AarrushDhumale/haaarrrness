from __future__ import annotations

from haaarrr.providers.sse import SSEEvent, parse_sse
from tests.helpers import collect, read_fixture, stream_of


async def test_1_2a_parses_event_and_data_pairs() -> None:
    out = await collect(parse_sse(stream_of("event: a\ndata: 1\n\nevent: b\ndata: 2\n\n")))
    assert out == [SSEEvent(event="a", data="1"), SSEEvent(event="b", data="2")]


async def test_1_2a_event_field_is_optional() -> None:
    out = await collect(parse_sse(stream_of("data: hello\n\n")))
    assert len(out) == 1
    assert out[0].data == "hello"
    assert out[0].event is None


async def test_1_2a_joins_multiple_data_lines() -> None:
    out = await collect(parse_sse(stream_of("data: line one\ndata: line two\n\n")))
    assert out == [SSEEvent(data="line one\nline two")]


async def test_1_2a_ignores_comment_lines() -> None:
    out = await collect(parse_sse(stream_of(": keep-alive\ndata: x\n\n: another\n\n")))
    assert out == [SSEEvent(data="x")]


async def test_1_2a_handles_crlf() -> None:
    out = await collect(parse_sse(stream_of("event: a\r\ndata: 1\r\n\r\n")))
    assert out == [SSEEvent(event="a", data="1")]


async def test_1_2a_strips_only_one_leading_space() -> None:
    out = await collect(parse_sse(stream_of("data:no-space\n\ndata:  two-spaces\n\n")))
    assert [e.data for e in out] == ["no-space", " two-spaces"]


async def test_1_2a_splits_on_first_colon_only() -> None:
    out = await collect(parse_sse(stream_of('data: {"a":"b:c"}\n\n')))
    assert out[0].data == '{"a":"b:c"}'


async def test_1_2a_does_not_dispatch_events_without_data() -> None:
    out = await collect(parse_sse(stream_of("event: lonely\n\ndata: y\n\n")))
    assert out == [SSEEvent(data="y")]


async def test_1_2a_dispatches_final_event_without_blank_line() -> None:
    out = await collect(parse_sse(stream_of("data: a\n\ndata: last")))
    assert [e.data for e in out] == ["a", "last"]


async def test_1_2a_survives_one_byte_chunks_incl_multibyte_utf8() -> None:
    text = "event: msg\ndata: héllo ✓ 🚀\n\nevent: msg\ndata: second\n\n"
    whole = await collect(parse_sse(stream_of(text)))
    chunked = await collect(parse_sse(stream_of(text, 1)))
    assert chunked == whole
    assert chunked[0].data == "héllo ✓ 🚀"


async def test_1_2a_recorded_openrouter_stream_drops_keepalives() -> None:
    text = read_fixture("openrouter-tool-call.sse")
    whole = await collect(parse_sse(stream_of(text)))
    assert len(whole) == 10
    assert all("OPENROUTER PROCESSING" not in e.data for e in whole)
    assert whole[-1].data == "[DONE]"
    for size in (1, 3, 7, 64):
        assert await collect(parse_sse(stream_of(text, size))) == whole


async def test_1_2a_recorded_anthropic_stream() -> None:
    text = read_fixture("anthropic-tool-call.sse")
    whole = await collect(parse_sse(stream_of(text)))
    assert len(whole) == 17
    assert whole[0].event == "message_start"
    assert whole[-1].event == "message_stop"
    for size in (1, 3, 7, 64):
        assert await collect(parse_sse(stream_of(text, size))) == whole
