"""The misreadings found by hand on 2026-12-26 stay fixed (docs/failures/gemini_review_patterns.md #90)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import committee_behaviour as B  # noqa: E402
import senate_subcommittees as Z  # noqa: E402
import transcript_predict as T  # noqa: E402


def sides(text):
    return [s for _, s in T.invites(text.upper())]


def test_a_voice_vote_is_not_an_invitation():
    for t in ("All those in favor signify by saying aye. Aye. All those opposed?", "All those in favor of adopting the substitute signify by saying aye.", "Seconded. All those in favor? Aye. Any opposed? The substitute is before us."):
        assert sides(t) == [], t


def test_invitations_are_heard():
    assert sides("Is there anyone here to speak in favor of the bill?") == ["for"]
    assert sides("Anyone here to speak in opposition?") == ["against"]
    assert sides("Is there anyone in the audience who wishes to speak in favor or in opposition?") == ["either"]


def test_a_failed_recommendation_is_a_vote():
    assert B.ending([("", "Subcommittee failed to recommend reporting (3-Y 5-N)", ""), ("", "Left in Education", "")]) == "stopped by its subcommittee"
    assert B.ending([("", "Left in Education", "")]) == "left with no vote"


def test_recommendations():
    assert Z.outcome("There's a motion and a second that the bill be carried over. All in favor?") == "put off"
    assert Z.outcome("I move that we recommend carrying this year.") == "put off"
    assert Z.outcome("Second. Seconded that House Bill 22 be recommended for reporting.") == "report"
    assert Z.outcome("It requires the commissioner to report its recommendations to the chairs.") == ""
    assert Z.outcome("I'm going to move that we take this by for the week.") == "later"
    assert Z.outcome("A second that the bill be gently PBI.") == "stop"


if __name__ == "__main__":
    test_a_voice_vote_is_not_an_invitation()
    test_invitations_are_heard()
    test_a_failed_recommendation_is_a_vote()
    test_recommendations()
    print("ok: invitations and recommendations")
