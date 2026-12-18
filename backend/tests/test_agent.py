from app import agent
from app.db import Database
from tests.fakes import FakeDialog, FakeEntity, FakeGroq, FakeMessage, FakeUserClient, make_tool_call


async def test_agent_executes_tool_calls_and_streams_final_reply(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        entity = FakeEntity(entity_id=10, title="Internships Channel", broadcast=True)
        user_client = FakeUserClient(
            dialogs=[FakeDialog(entity, unread_count=2)],
            get_entity_result=entity,
            messages=[FakeMessage("SWE Intern @ Acme https://acme.test", sender_id=None)],
        )
        groq = FakeGroq(
            [
                [
                    make_tool_call(
                        "tc1",
                        "read_chat_messages",
                        {"target": "Internships Channel", "mode": "last", "count": 10},
                    )
                ],
                "• **SWE Intern @ Acme**: https://acme.test",
            ]
        )

        events = []
        async for ev in agent.run_agent_stream(
            user_client=user_client,
            db=db,
            user_message="Extract all internships from Internships Channel",
            groq_client=groq,
        ):
            events.append(ev)

        names = [e["event"] for e in events]
        assert "tool_start" in names
        assert "tool_done" in names
        assert "token" in names
        done_ev = [e for e in events if e["event"] == "done"][-1]
        assert "SWE Intern @ Acme" in done_ev["data"]["content"]
        assert done_ev["data"]["tool_events"][0]["name"] == "read_chat_messages"
        # Verify tool result sent back to Groq actually contained the fetched message
        second_call_msgs = groq.calls[1]["messages"]
        assert any("SWE Intern @ Acme" in str(m.get("content", "")) for m in second_call_msgs)
    finally:
        db.close()


async def test_agent_can_create_schedule_via_tool(tmp_path):
    db = Database(tmp_path / "app.db")
    try:
        user_client = FakeUserClient()
        groq = FakeGroq(
            [
                [
                    make_tool_call(
                        "tc1",
                        "upsert_schedule",
                        {"name": "Morning Brief", "time_hhmm": "08:30", "prompt": "What did I miss?"},
                    )
                ],
                "Scheduled Morning Brief for 08:30.",
            ]
        )

        content, tool_events = await agent.run_agent_once(
            user_client=user_client,
            db=db,
            user_message="Schedule a morning brief every day at 8:30am",
            user_timezone="Africa/Addis_Ababa",
            groq_client=groq,
        )

        assert "08:30" in content
        assert len(tool_events) == 1
        schedules = await db.list_schedules()
        assert len(schedules) == 1
        assert schedules[0]["time_hhmm"] == "08:30"
        assert schedules[0]["timezone"] == "Africa/Addis_Ababa"
    finally:
        db.close()
