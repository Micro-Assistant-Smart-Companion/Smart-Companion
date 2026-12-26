"""Routing and reply-shape tests. No internet and no API key needed: the AI call is replaced by a fake."""
import unittest
from unittest import mock

from app import intent, llm, live

CASES = [
    ("hi", "chat"),
    ("Who are you?", "chat"),
    ("who made you", "chat"),
    ("thank you", "chat"),
    ("my BP is 130/85 today", "chat"),
    ("what is a blackhole", "answer"),
    ("why is the sky blue?", "answer"),
    ("explain photosynthesis", "answer"),
    ("difference between virus and bacteria", "answer"),
    ("clean my study desk", "task"),
    ("how do I make biryani", "task"),
    ("Plan today's exam preparation", "task"),
    ("explain photosynthesis step by step", "task"),
    ("what is the nifty and sensex today", "live"),
    ("current price of tomato in kolkata market", "live"),
    ("what is the online market price of vegetables in kolkata?", "live"),
    ("what is the tourism market", "live"),
    ("what is the weather in Delhi today", "live"),
    ("where can I get nannies for my children", "service"),
    ("I need a caretaker for my father", "service"),
    ("looking for home nurse for my mother in Kolkata", "service"),
    ("hospitals near me", "hospitals"),
    ("nearest pharmacy", "hospitals"),
    ("Explain this concept simply", "clarify"),
    ("write a 3000 word essay on the French revolution", "answer"),
    # friend mode
    ("I am a little distressed today", "support"),
    ("i feel depressed today", "support"),
    ("cheer me up", "support"),
    ("I'm bored", "support"),
    ("suggest some funny movies", "support"),
    ("mann nahi lag raha aaj", "support"),
    ("I feel fine", "chat"),
    ("lets play a quiz game togetehr", "support"),
    ("i wanna gossip with you", "support"),
    ("quiz me on movies", "support"),
    ("tell me something interesting", "support"),
    ("i feel hopeless, i am a burden", "support"),
]


class RoutingTable(unittest.TestCase):
    def test_kinds(self):
        for text, want in CASES:
            with self.subTest(text=text):
                self.assertEqual(intent.classify(text)["kind"], want)

    def test_friend_mode_keeps_going_over_several_turns(self):
        low = [{"role": "user", "content": "I am bored"},
               {"role": "assistant", "content": "Want to try something fun? Singing, scribbling or a short walk?"}]
        self.assertEqual(intent.classify("I like singing", low)["kind"], "support")
        mov = [{"role": "user", "content": "suggest some funny movies"},
               {"role": "assistant", "content": "Try 3 Idiots, Andaz Apna Apna or Chhichhore."}]
        self.assertEqual(intent.classify("more movies please", mov)["kind"], "support")
        long = [{"role": "user", "content": "I am a little distressed today"}, {"role": "assistant", "content": "a"},
                {"role": "user", "content": "i like watching movies"}, {"role": "assistant", "content": "b"},
                {"role": "user", "content": "comedy movie in english"}, {"role": "assistant", "content": "c"},
                {"role": "user", "content": "ok thanks"}, {"role": "assistant", "content": "d"}]
        self.assertEqual(intent.classify("i like dancing", long)["kind"], "support")
        self.assertEqual(intent.classify("anything you want", [{"role": "user", "content": "lets play a quiz game"},
                         {"role": "assistant", "content": "Pick a topic?"}])["kind"], "support")
        # a real question still gets a real answer, even in a friendly chat
        self.assertEqual(intent.classify("what is a black hole", low)["kind"], "answer")

    def test_a_quiz_game_stays_a_game(self):
        turns = ["lets play a quiz game together", "zebraa that was easy, level up", "is it peacock?", "niceee",
                 "we were playing quiz", "let's play, you start, topic is finance", "zebra",
                 "A fee you pay when buying a stock", "?"]
        hist = []
        for u in turns:
            with self.subTest(text=u):
                self.assertEqual(intent.classify(u, hist)["kind"], "support")
            hist += [{"role": "user", "content": u}, {"role": "assistant", "content": "ok"}]
        # a real question or task in the middle of the game still gets its own kind
        self.assertEqual(intent.classify("what is a black hole", hist)["kind"], "answer")
        self.assertEqual(intent.classify("clean my study desk", hist)["kind"], "task")

    def test_elaborate_continues_the_last_answer(self):
        hist = [{"role": "user", "content": "what is a blackhole"},
                {"role": "assistant", "content": "A black hole is a region of space where gravity is very strong."}]
        self.assertEqual(intent.classify("elaborate", hist)["kind"], "answer")
        steps = [{"role": "assistant", "content": "Step 1: Clear the desk. Step 2: Sort papers."}]
        self.assertEqual(intent.classify("more", steps)["kind"], "followup_steps")

    def test_domain(self):
        self.assertEqual(intent.domain_of("what is diabetes"), "patient")
        self.assertEqual(intent.domain_of("explain newton's laws for my exam"), "student")
        self.assertEqual(intent.domain_of("what is a blackhole"), "general")


LONG_ANSWER = ("A black hole is a place in space where gravity is so strong that nothing can escape it.\n\n"
               "It forms when a very heavy star runs out of fuel and collapses.\n\n"
               "Think of pressing a huge ball of clay into a tiny marble.")


class ReplyShapes(unittest.TestCase):
    def test_answer_is_full_and_keeps_explore_more(self):
        with mock.patch.object(llm, "_call_model", return_value=(LONG_ANSWER, 0.1)):
            r = llm.decompose_task("what is a blackhole")
        self.assertEqual(r["kind"], "answer")
        self.assertTrue(r["is_chat"])
        self.assertIn("\n\n", r["steps"][0]["text"])

    def test_handoff_marker_is_removed_and_flagged(self):
        with mock.patch.object(llm, "_call_model", return_value=("That is a big one for me.\n[[HANDOFF]]", 0.1)):
            r = llm.decompose_task("write a 3000 word essay on the French revolution")
        self.assertTrue(r["handoff"])
        self.assertNotIn("HANDOFF", r["steps"][0]["text"])

    def test_chat_temperature_is_higher_than_steps(self):
        seen = {}

        def fake(messages, temperature=0.4, max_tokens=700):
            seen["t"] = temperature
            return "Hello! How can I help?", 0.1
        with mock.patch.object(llm, "_call_model", side_effect=fake):
            llm.decompose_task("hi")
        self.assertGreater(seen["t"], 0.6)

    def test_live_uses_search_and_falls_back_honestly(self):
        with mock.patch.object(live, "live_answer", return_value="Nifty 50 closed at 24,000 (source: NSE)."):
            r = llm.decompose_task("nifty today")
        self.assertEqual(r["kind"], "live")
        self.assertTrue(r["handoff"])
        with mock.patch.object(live, "live_answer", return_value=None):
            r = llm.decompose_task("nifty today")
        self.assertIn("won't guess", r["steps"][0]["text"])
        self.assertTrue(r["links"])

    def test_service_has_real_search_links_and_no_invented_names(self):
        with mock.patch.object(llm, "_call_model", return_value=("- Check ID and references.", 0.1)):
            r = llm.decompose_task("I need a caretaker for my father in Kolkata")
        self.assertEqual(r["kind"], "service")
        self.assertTrue(all(l["url"].startswith("https://www.google.com/") for l in r["links"]))
        self.assertIn("Kolkata", r["links"][0]["url"])

    def test_hospitals_asks_the_page_to_open_its_panel(self):
        r = llm.decompose_task("hospitals near me")
        self.assertEqual(r["action"], "nearby_hospitals")

    def test_vague_explain_asks_which_concept(self):
        r = llm.decompose_task("Explain this concept simply")
        self.assertTrue(r["steps"][0]["clarify"])
        self.assertFalse(r["is_final"])

    def test_prose_instead_of_json_is_shown_not_an_error(self):
        with mock.patch.object(llm, "_call_model", return_value=("Sure, here is a thought.", 0.1)):
            r = llm.decompose_task("do the thing please")     # routed to the old step logic
        self.assertFalse(r.get("was_error"))

    def test_task_still_returns_steps(self):
        js = '{"steps":[{"step":1,"text":"Clear the desk","time":"~5 min"},{"step":2,"text":"Sort","time":"~5 min"},{"step":3,"text":"Wipe","time":"~5 min"}],"is_final":false}'
        with mock.patch.object(llm, "_call_model", return_value=(js, 0.1)):
            r = llm.decompose_task("clean my study desk")
        self.assertEqual(len(r["steps"]), 3)
        self.assertFalse(r.get("is_chat", False))


class CleanText(unittest.TestCase):
    def test_clean(self):
        t = live.clean_text("**Nifty** is up 【2†L6-L10】\n\n\n\n* item")
        self.assertEqual(t, "Nifty is up \n\n- item".replace(" \n", "\n"))


if __name__ == "__main__":
    unittest.main()