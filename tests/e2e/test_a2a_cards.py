"""A2A card-building smoke test (no SDK needed; cards are dependency-free)."""

from reelforge.a2a.cards import ALL_AGENT_NAMES, build_agent_card, build_all_cards


def test_every_agent_has_a_card():
    cards = build_all_cards()
    assert set(cards) == set(ALL_AGENT_NAMES)
    for name, card in cards.items():
        assert card["name"]
        assert card["protocolVersion"] == "1.0"
        assert card["supportedInterfaces"][0]["protocolBinding"] == "JSONRPC"
        assert card["skills"], f"agent {name} must expose >=1 skill"
        assert card["capabilities"]


def test_card_skill_ids_are_kebab():
    card = build_agent_card("clip_discovery")
    for s in card["skills"]:
        assert "-" in s["id"] or s["id"].islower()
