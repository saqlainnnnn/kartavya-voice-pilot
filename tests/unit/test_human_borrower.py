"""You as the Borrower: one typed line per reply, with /push and /bye markers."""

from kartavya.sim.borrower import BorrowerReply
from kartavya.sim.human import HumanBorrower


def human(*lines: str) -> tuple[HumanBorrower, list[str]]:
    queue, shown = list(lines), []

    def read(prompt: str) -> str:
        if not queue:
            raise EOFError
        return queue.pop(0)

    return HumanBorrower(read, shown.append), shown


def test_a_typed_line_is_the_reply_and_the_agent_is_shown():
    borrower, shown = human("Yes, this is Rahul.")

    assert borrower.opening() == "Hello?"
    assert borrower.reply("Is this Rahul?") == BorrowerReply("Yes, this is Rahul.")
    assert shown == ["You: Hello?", "Agent: Is this Rahul?"]


def test_markers_set_the_flags_and_are_not_spoken():
    borrower, _ = human("I said no. /push /bye")

    assert borrower.reply("Are you sure?") == BorrowerReply(
        "I said no.", agent_pushed=True, wants_to_hang_up=True
    )


def test_blank_lines_are_asked_again_and_a_bare_bye_hangs_up():
    borrower, _ = human("", "   ", "/bye")

    assert borrower.reply("Hello?") == BorrowerReply("Goodbye.", wants_to_hang_up=True)


def test_end_of_input_hangs_up():
    borrower, _ = human()

    assert borrower.reply("Hello?").wants_to_hang_up
