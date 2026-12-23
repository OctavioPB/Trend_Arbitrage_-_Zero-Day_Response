"""A database outage must not lose messages, and bad data must not block the stream."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import psycopg2
import pytest
from kafka import TopicPartition

from streaming._offsets import poll_for_assignment
from streaming.classifier_stream import ClassifierStream

_A, _B = TopicPartition("raw_signals", 0), TopicPartition("raw_signals", 1)


@pytest.mark.parametrize(
    ("error", "finished"), [(psycopg2.OperationalError("down"), False), (ValueError("bad"), True)]
)
def test_only_database_outages_are_read_again(error: Exception, finished: bool) -> None:
    stream, consumer = ClassifierStream(config={"micro_batch_size": 1}), MagicMock()
    with (
        patch("streaming.classifier_stream.filter_new_events", side_effect=lambda events: events),
        patch.object(stream, "_classify_and_store", side_effect=error),
    ):
        assert stream._process_batch([(_A, SimpleNamespace(offset=1), {})], consumer) is finished
    consumer.commit.assert_not_called()


def test_rewind_goes_to_first_message_of_each_partition() -> None:
    consumer = MagicMock()
    messages = [(tp, SimpleNamespace(offset=o), {}) for tp, o in ((_A, 7), (_B, 3), (_A, 5))]
    with patch("streaming.classifier_stream.time.sleep"):
        ClassifierStream(config={"micro_batch_size": 1})._rewind(messages, consumer)
    assert consumer.seek.call_args_list == [call(_A, 5), call(_B, 3)]


def test_repeated_events_are_not_classified_but_offsets_advance() -> None:
    stream, consumer = ClassifierStream(config={"micro_batch_size": 1}), MagicMock()
    with (
        patch("streaming.classifier_stream.filter_new_events", return_value=[]),
        patch("streaming.classifier_stream.psycopg2.connect"),
        patch("streaming.classifier_stream.commit_offsets"),
        patch.object(stream, "_classify_and_store") as classify,
    ):
        assert stream._process_batch([(_A, SimpleNamespace(offset=1), {})], consumer) is True
    classify.assert_not_called()
    consumer.commit.assert_called_once()


def test_messages_returned_by_the_first_poll_are_read_again() -> None:
    consumer = MagicMock()
    consumer.poll.return_value = {_A: [SimpleNamespace(offset=4), SimpleNamespace(offset=5)]}
    poll_for_assignment(consumer)
    consumer.seek.assert_called_once_with(_A, 4)
