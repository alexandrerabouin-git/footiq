import json
import time
import unittest
from types import SimpleNamespace
from unittest import mock

import httpx

from app import assistant


def _response(status: int, body: dict, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers or {},
                          request=httpx.Request("POST", "https://example.test"))


def _reply(content: str = "", tool_calls: list | None = None) -> dict:
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = tool_calls
    return {"choices": [{"message": message}], "usage": {"total_tokens": 10}}


class PickTests(unittest.TestCase):
    def test_matches_without_accents_or_case(self):
        choices = {"left": "Défenseur central", "right": "Ailier"}
        self.assertEqual(assistant._pick("defenseur CENTRAL", choices, "Poste"), "left")
        self.assertEqual(assistant._pick("ailie", choices, "Poste"), "right")

    def test_unknown_value_lists_the_choices_for_the_model(self):
        with self.assertRaises(assistant.ToolError) as ctx:
            assistant._pick("gardien", {"a": "Ailier"}, "Poste")
        self.assertIn("Ailier", str(ctx.exception))


class SearchTests(unittest.TestCase):
    def setUp(self):
        club = lambda i, name: SimpleNamespace(id=i, name=name, league="LaLiga")  # noqa: E731
        player = SimpleNamespace(id="p1", name="Dani Díaz", team="Real Sociedad", league="LaLiga",
                                 position_detail="Ailier", position="Attaquant", age=20, minutes=900,
                                 in_cohort=True)
        dataset = SimpleNamespace(clubs={"t1": club("t1", "Barcelona"), "t2": club("t2", "Real Madrid"),
                                         "t3": club("t3", "Paris Saint-Germain")},
                                  players={"p1": player})
        patcher = mock.patch.object(assistant, "get_dataset", return_value=dataset)
        patcher.start()
        self.addCleanup(patcher.stop)

    def clubs(self, query):
        return [c["nom"] for c in assistant.trouver(query)["clubs"]]

    def test_nicknames_and_french_names(self):
        self.assertEqual(self.clubs("Barça"), ["Barcelona"])
        self.assertEqual(self.clubs("FC Barcelone"), ["Barcelona"])
        self.assertEqual(self.clubs("PSG"), ["Paris Saint-Germain"])

    def test_filler_words_and_several_names(self):
        self.assertEqual(self.clubs("Real Madrid CF"), ["Real Madrid"])
        self.assertEqual(self.clubs("Real Madrid et barca"), ["Real Madrid", "Barcelona"])

    def test_typos_and_accents(self):
        self.assertEqual([p["nom"] for p in assistant.trouver("dani diiaz")["joueurs"]], ["Dani Díaz"])

    def test_mentions_detect_clubs_cited_in_a_question(self):
        self.assertEqual(assistant._mentions("le PSG presse-t-il plus que l'OM ?"),
                         ["Paris Saint-Germain", "Marseille"])
        self.assertEqual(assistant._mentions("Real Madrid ou barca ?"), ["Barcelona", "Real Madrid"])
        self.assertEqual(assistant._mentions("capitale de la France"), [])
        self.assertEqual(assistant._mentions("capitale de l'Italie, Rome ?"), [])

    def test_tools_accept_a_name_instead_of_an_id(self):
        player, others = assistant._resolve("dani diaz", "player")
        self.assertEqual((player.id, others), ("p1", []))
        self.assertEqual(assistant._resolve("p1", "player")[0].id, "p1")
        self.assertEqual(assistant._resolve("Barça", "club")[0].id, "t1")

    def test_equally_likely_homonyms_ask_the_model_to_choose(self):
        twin = SimpleNamespace(id="p2", name="Dani Díaz", team="Sevilla", league="LaLiga",
                               position_detail="Ailier", position="Attaquant", age=22, minutes=800,
                               in_cohort=True)
        assistant.get_dataset().players["p2"] = twin
        with self.assertRaises(assistant.ToolError) as ctx:
            assistant._resolve("Dani Díaz", "player")
        self.assertIn("p1", str(ctx.exception))
        self.assertIn("p2", str(ctx.exception))
        # l'un joue nettement plus que l'autre : il est choisi, l'autre est signalé
        twin.minutes = 100
        player, others = assistant._resolve("Dani Díaz", "player")
        self.assertEqual((player.id, [o.id for o in others]), ("p1", ["p2"]))

    def test_nothing_found_says_so(self):
        self.assertIn("message", assistant.trouver("zzzz"))


class TidyTests(unittest.TestCase):
    def test_tables_become_lists_and_emojis_disappear(self):
        text = ("### 1️⃣ Style\n| Aspect | Real | Barça |\n|---|---|---|\n"
                "| Possession | 78e centile | 100e centile |\nFin \U0001F3AF")
        tidy = assistant._tidy(text)
        self.assertNotIn("|", tidy)
        self.assertIn("- Possession — Real : 78e centile ; Barça : 100e centile", tidy)
        self.assertNotIn("\U0001F3AF", tidy)

    def test_two_separate_club_reports_are_merged_into_a_comparison(self):
        merged = assistant._merge_reports([{"kind": "club", "id": "a", "compare": None},
                                           {"kind": "club", "id": "b", "compare": None}])
        self.assertEqual(merged, [{"kind": "club", "id": "a", "compare": "b"}])


class UnaskedFilterTests(unittest.TestCase):
    def test_position_and_age_are_dropped_when_the_question_does_not_ask(self):
        raw = json.dumps({"stat": "passes décisives", "poste": "Milieu central", "age_max": 40})
        self.assertEqual(json.loads(assistant._unasked_filters(raw, "meilleur passeur de liga")),
                         {"stat": "passes décisives"})

    def test_filters_asked_by_the_question_are_kept(self):
        raw = json.dumps({"stat": "buts", "poste": "Ailier", "age_max": 21})
        kept = json.loads(assistant._unasked_filters(raw, "meilleur ailier buteur de moins de 21 ans"))
        self.assertEqual(kept["poste"], "Ailier")
        self.assertEqual(kept["age_max"], 21)


def visitor(ip="203.0.113.7", **headers):
    """Requête HTTP minimale : en-têtes et adresse du client."""
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host=ip))


def quota_settings(limit=0, bypass=""):
    return SimpleNamespace(assistant_daily_limit=limit, assistant_bypass_key=bypass)


class ChatCacheTests(unittest.TestCase):
    def setUp(self):
        assistant._answers.clear()
        self.addCleanup(assistant._answers.clear)
        patcher = mock.patch.object(assistant, "get_settings", return_value=quota_settings())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_same_single_question_is_answered_from_cache(self):
        reply = {"answer": "ok", "links": [], "steps": [], "reports": [], "model": "m", "tokens": 50,
                 "seconds": 2}
        with mock.patch.object(assistant, "answer", return_value=reply) as answer:
            first = assistant.chat(assistant.ChatRequest(question="Que vaut Bakwa ?"), visitor())
            second = assistant.chat(assistant.ChatRequest(question="que vaut bakwa"), visitor())
        self.assertEqual(answer.call_count, 1)
        self.assertEqual(first["tokens"], 50)
        self.assertTrue(second["cached"])
        self.assertEqual(second["tokens"], 0)

    def test_negative_answers_are_not_cached_and_fresh_skips_the_cache(self):
        negative = {"answer": "Le meilleur buteur n'est pas présent dans la base.", "tokens": 9}
        positive = {"answer": "Estéban Lepaul, 11 buts.", "tokens": 9}
        ask = lambda fresh=False: assistant.chat(assistant.ChatRequest(  # noqa: E731
            question="meilleur buteur de ligue 1", fresh=fresh), visitor())
        with mock.patch.object(assistant, "answer", side_effect=[negative, positive, positive]) as answer:
            ask()
            self.assertEqual(assistant._answers, {})
            ask()
            self.assertTrue(ask().get("cached"))
            ask(fresh=True)
        self.assertEqual(answer.call_count, 3)

    def test_only_the_question_is_sent_to_the_model(self):
        with mock.patch.object(assistant, "answer", return_value={"answer": "ok"}) as answer:
            assistant.chat(assistant.ChatRequest(question="  et son contrat ?  "), visitor())
        self.assertEqual(answer.call_args[0][0], [{"role": "user", "content": "et son contrat ?"}])


class DailyQuotaTests(unittest.TestCase):
    """Une question par visiteur et par jour ; réponses en cache gratuites ; clé de démo."""

    def setUp(self):
        assistant._answers.clear()
        assistant._quota.clear()
        self.addCleanup(assistant._answers.clear)
        self.addCleanup(assistant._quota.clear)
        patcher = mock.patch.object(assistant, "get_settings",
                                    return_value=quota_settings(limit=1, bypass="demo-key"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, question, http=None):
        return assistant.chat(assistant.ChatRequest(question=question), http or visitor())

    def test_second_new_question_of_the_day_is_refused(self):
        with mock.patch.object(assistant, "answer", return_value={"answer": "ok"}):
            self.assertEqual(self.ask("Que vaut Bakwa ?")["remaining"], 0)
            with self.assertRaises(assistant.HTTPException) as refused:
                self.ask("Et Doku ?")
        self.assertEqual(refused.exception.status_code, 429)

    def test_cached_answers_are_free_and_other_visitors_keep_their_question(self):
        with mock.patch.object(assistant, "answer", return_value={"answer": "ok"}) as answer:
            self.ask("Que vaut Bakwa ?")
            self.assertTrue(self.ask("que vaut bakwa")["cached"])
            self.ask("Et Doku ?", visitor("198.51.100.4"))
        self.assertEqual(answer.call_count, 2)

    def test_failed_answer_gives_the_question_back(self):
        with mock.patch.object(assistant, "answer", side_effect=assistant.Unavailable("quota")):
            with self.assertRaises(assistant.HTTPException):
                self.ask("Que vaut Bakwa ?")
        self.assertEqual(assistant._remaining(assistant._visitor(visitor())), 1)

    def test_demo_key_lifts_the_limit(self):
        demo = visitor(**{"x-footiq-key": "demo-key"})
        with mock.patch.object(assistant, "answer", return_value={"answer": "ok"}):
            for question in ("Bakwa ?", "Doku ?", "Olise ?"):
                self.assertNotIn("remaining", self.ask(question, demo))
            with self.assertRaises(assistant.HTTPException):
                self.ask("Yamal ?", visitor(**{"x-footiq-key": "wrong"}))
                self.ask("Kane ?", visitor(**{"x-footiq-key": "wrong"}))

    def test_real_address_is_read_behind_the_proxy_and_never_stored(self):
        proxied = visitor("10.0.0.2", **{"x-forwarded-for": "203.0.113.9, 10.0.0.2"})
        key = assistant._visitor(proxied)
        self.assertEqual(key, assistant._visitor(visitor("203.0.113.9")))
        self.assertNotIn("203.0.113.9", key)


class ProviderFallbackTests(unittest.TestCase):
    def setUp(self):
        assistant._cooldown.clear()
        self.addCleanup(assistant._cooldown.clear)
        settings = SimpleNamespace(groq_api_key="g", zai_api_key="z")
        patcher = mock.patch.object(assistant, "get_settings", return_value=settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_saturated_model_hands_over_to_the_next_one(self):
        calls = []

        def post(url, json, **_):
            calls.append(json["model"])
            if json["model"] == "openai/gpt-oss-120b":
                return _response(429, {"error": "rate"}, {"retry-after": "12"})
            return _response(200, _reply("ok"))

        with mock.patch.object(assistant.httpx, "post", side_effect=post):
            message, model, _ = assistant._complete([{"role": "user", "content": "?"}], True)

        self.assertEqual(message["content"], "ok")
        self.assertIn("gpt-oss-20b", model)
        self.assertEqual(calls, ["openai/gpt-oss-120b", "openai/gpt-oss-20b"])
        # le modèle saturé est mis de côté pendant la durée demandée
        self.assertGreater(assistant._cooldown["openai/gpt-oss-120b"], time.time() + 10)

    def test_daily_quota_benches_the_model_for_an_hour(self):
        def post(url, json, **_):
            if json["model"] == "openai/gpt-oss-120b":
                return _response(429, {"error": {"message": "Rate limit reached on tokens per day (TPD)"}},
                                 {"retry-after": "5"})
            return _response(200, _reply("ok"))

        with mock.patch.object(assistant.httpx, "post", side_effect=post):
            assistant._complete([{"role": "user", "content": "?"}], True)
        self.assertGreater(assistant._cooldown["openai/gpt-oss-120b"], time.time() + 3000)

    def test_relay_error_with_status_200_moves_to_the_next_model(self):
        def post(url, json, **_):
            if json["model"] == "openai/gpt-oss-120b":
                return _response(200, {"error": {"message": "upstream overloaded"}})
            return _response(200, _reply("ok"))

        with mock.patch.object(assistant.httpx, "post", side_effect=post):
            message, model, _ = assistant._complete([{"role": "user", "content": "?"}], True)
        self.assertEqual(message["content"], "ok")
        self.assertIn("gpt-oss-20b", model)

    def test_cloudflare_needs_its_account_id_in_the_url(self):
        cloudflare = next(p for p in assistant.PROVIDERS if p.label == "Cloudflare")
        without = SimpleNamespace(cloudflare_api_token="t", cloudflare_account_id="")
        with_id = SimpleNamespace(cloudflare_api_token="t", cloudflare_account_id="abc123")
        self.assertFalse(cloudflare.ready(without))
        self.assertTrue(cloudflare.ready(with_id))
        self.assertIn("/accounts/abc123/ai/v1/chat/completions", cloudflare.endpoint(with_id))

    def test_gives_up_when_every_model_is_out_for_long(self):
        with mock.patch.object(assistant.httpx, "post",
                               return_value=_response(429, {}, {"retry-after": "600"})):
            with self.assertRaises(assistant.Unavailable):
                assistant._complete([{"role": "user", "content": "?"}], True)

    def test_no_key_means_unavailable(self):
        with mock.patch.object(assistant, "get_settings",
                               return_value=SimpleNamespace(groq_api_key="", zai_api_key="")):
            with self.assertRaises(assistant.Unavailable):
                assistant._complete([], True)


class AnswerLoopTests(unittest.TestCase):
    def test_runs_tools_then_links_the_players_named_in_the_answer(self):
        player = SimpleNamespace(id="p1", name="Dani Díaz", team="Real Sociedad", image_url=None)
        dataset = SimpleNamespace(players={"p1": player}, clubs={})
        replies = iter([
            ({"content": "", "tool_calls": [{"id": "c1", "function": {
                "name": "trouver", "arguments": json.dumps({"nom": "dani diaz"})}}]}, "m", 5),
            ({"content": "", "tool_calls": [{"id": "c2", "function": {
                "name": "fiche_joueur", "arguments": json.dumps({"id": "p1"})}}]}, "m", 5),
            # espace insécable et accent : le lien doit quand même être retrouvé
            ({"content": "**Dani Díaz** est un ailier créateur."}, "m", 5),
        ])
        fake_tool = mock.Mock(return_value={"joueurs": [{"id": "p1", "nom": "Dani Díaz"}], "clubs": []})
        with mock.patch.object(assistant, "_complete", side_effect=lambda *_, **__: next(replies)), \
                mock.patch.object(assistant, "get_dataset", return_value=dataset), \
                mock.patch.object(assistant, "system_prompt", return_value="sys"), \
                mock.patch.dict(assistant.TOOLS, {"trouver": fake_tool, "fiche_joueur": mock.Mock(
                    return_value={"id": "p1", "nom": "Dani Díaz"})}):
            result = assistant.answer([{"role": "user", "content": "Dani Díaz ?"}])

        fake_tool.assert_called_once_with(nom="dani diaz")
        self.assertEqual(result["steps"], ["Recherche « dani diaz »", "Fiche de Dani Díaz"])
        self.assertEqual([link["id"] for link in result["links"]], ["p1"])
        self.assertTrue(result["answer"].startswith("**Dani"))

    def test_report_tool_attaches_charts_to_the_answer(self):
        player = SimpleNamespace(id="p1", name="Dilane Bakwa", team="Lille", image_url=None)
        dataset = SimpleNamespace(players={"p1": player}, clubs={})
        replies = iter([
            ({"content": "", "tool_calls": [{"id": "c1", "function": {
                "name": "rapport_joueur", "arguments": json.dumps({"id": "p1"})}}]}, "m", 5),
            ({"content": "Rapport sur Dilane Bakwa."}, "m", 5),
        ])
        fake_tool = mock.Mock(return_value={"id": "p1", "nom": "Dilane Bakwa"})
        with mock.patch.object(assistant, "_complete", side_effect=lambda *_, **__: next(replies)),                 mock.patch.object(assistant, "get_dataset", return_value=dataset),                 mock.patch.object(assistant, "system_prompt", return_value="sys"),                 mock.patch.dict(assistant.TOOLS, {"rapport_joueur": fake_tool}):
            result = assistant.answer([{"role": "user", "content": "rapport sur Bakwa"}])

        self.assertEqual(result["reports"], [{"kind": "player", "id": "p1", "compare": None}])
        self.assertEqual(result["steps"], ["Rapport sur Dilane Bakwa"])

    def _run(self, replies, tools=None, dataset=None):
        replies = iter(replies)
        dataset = dataset or SimpleNamespace(players={}, clubs={})
        with mock.patch.object(assistant, "_complete", side_effect=lambda *_, **__: next(replies)),                 mock.patch.object(assistant, "get_dataset", return_value=dataset),                 mock.patch.object(assistant, "system_prompt", return_value="sys"),                 mock.patch.dict(assistant.TOOLS, tools or {}):
            return assistant.answer([{"role": "user", "content": "?"}])

    def test_empty_answer_benches_the_model_and_lets_the_next_one_write(self):
        assistant._cooldown.clear()
        self.addCleanup(assistant._cooldown.clear)
        call = ({"content": "", "tool_calls": [{"id": "c1", "function": {
            "name": "trouver", "arguments": json.dumps({"nom": "x"})}}]}, "Groq · a", 5)
        tools = {"trouver": mock.Mock(return_value={"joueurs": [], "clubs": []})}
        result = self._run([call, ({"content": "  "}, "NVIDIA · b", 5),
                            ({"content": "Réponse."}, "Groq · a", 5)], tools)
        self.assertEqual(result["answer"], "Réponse.")
        self.assertGreater(assistant._cooldown["b"], time.time() + 60)
        # vide jusqu'au bout : échec (question rendue, rien en cache) plutôt qu'une réponse vide
        with self.assertRaises(assistant.Unavailable):
            self._run([call] + [({"content": ""}, "NVIDIA · b", 5)] * assistant.MAX_TOOL_ROUNDS)

    def test_answer_without_consulting_the_base_is_refused(self):
        # le modèle répond de mémoire (« Paris ») sans appeler d'outil
        result = self._run([({"content": "La capitale de la France est Paris."}, "m", 5)])
        self.assertTrue(result["out_of_scope"])
        self.assertNotIn("Paris", result["answer"])

    def test_off_topic_is_overruled_when_the_question_cites_the_base(self):
        club = SimpleNamespace(id="t1", name="Lens", league="Ligue 1", image_url=None)
        replies = [
            ({"content": "", "tool_calls": [{"id": "c1", "function": {
                "name": "hors_sujet", "arguments": "{}"}}]}, "m", 5),
            ({"content": "", "tool_calls": [{"id": "c2", "function": {
                "name": "fiche_club", "arguments": json.dumps({"id": "t1"})}}]}, "m", 5),
            ({"content": "Lens presse haut."}, "m", 5),
        ]
        replies_iter = iter(replies)
        with mock.patch.object(assistant, "_complete", side_effect=lambda *_, **__: next(replies_iter)),                 mock.patch.object(assistant, "get_dataset",
                                  return_value=SimpleNamespace(players={}, clubs={"t1": club})),                 mock.patch.object(assistant, "system_prompt", return_value="sys"),                 mock.patch.dict(assistant.TOOLS, {"fiche_club": mock.Mock(return_value={"id": "t1"})}):
            result = assistant.answer([{"role": "user", "content": "Lens presse-t-il haut ?"}])
        self.assertFalse(result.get("out_of_scope"))
        self.assertEqual(result["answer"], "Lens presse haut.")

    def test_off_topic_tool_stops_with_the_refusal(self):
        result = self._run([({"content": "", "tool_calls": [{"id": "c1", "function": {
            "name": "hors_sujet", "arguments": "{}"}}]}, "m", 5)])
        self.assertTrue(result["out_of_scope"])
        self.assertEqual(result["answer"], assistant.REFUSAL)

    def test_club_report_is_attached(self):
        club = SimpleNamespace(id="t1", name="Lens", league="Ligue 1", image_url=None)
        result = self._run(
            [({"content": "", "tool_calls": [{"id": "c1", "function": {
                "name": "rapport_club", "arguments": json.dumps({"id": "t1"})}}]}, "m", 5),
             ({"content": "Rapport sur Lens."}, "m", 5)],
            tools={"rapport_club": mock.Mock(return_value={"id": "t1", "nom": "Lens"})},
            dataset=SimpleNamespace(players={}, clubs={"t1": club}))
        self.assertEqual(result["reports"], [{"kind": "club", "id": "t1", "compare": None}])
        self.assertEqual([link["id"] for link in result["links"]], ["t1"])

    def test_saying_data_is_missing_despite_results_is_sent_back(self):
        lepaul = SimpleNamespace(id="p1", name="Estéban Lepaul", team="Rennes", image_url=None)
        result = self._run(
            [({"content": "", "tool_calls": [{"id": "c1", "function": {
                "name": "classement", "arguments": json.dumps({"stat": "Buts"})}}]}, "m", 5),
             ({"content": "Le meilleur buteur n'est pas présent dans la base."}, "m", 5),
             ({"content": "**Estéban Lepaul** (Rennes), 11 buts."}, "m", 5)],
            tools={"classement": mock.Mock(return_value={"stat": "Buts", "joueurs": [
                {"id": "p1", "nom": "Estéban Lepaul", "stat": 11}]})},
            dataset=SimpleNamespace(players={"p1": lepaul}, clubs={}))
        self.assertEqual(result["answer"], "**Estéban Lepaul** (Rennes), 11 buts.")
        self.assertIn("Vérification : les données existent, nouvelle rédaction", result["steps"])

    def test_entity_described_without_reading_its_data_is_sent_back(self):
        club = SimpleNamespace(id="t1", name="Barcelona", league="LaLiga", image_url=None)
        result = self._run(
            [({"content": "", "tool_calls": [{"id": "c1", "function": {
                "name": "trouver", "arguments": json.dumps({"nom": "barca"})}}]}, "m", 5),
             # décrit le club sans avoir ouvert sa fiche : renvoyé au modèle
             ({"content": "Barcelona presse au 98e centile."}, "m", 5),
             ({"content": "", "tool_calls": [{"id": "c2", "function": {
                 "name": "fiche_club", "arguments": json.dumps({"id": "t1"})}}]}, "m", 5),
             ({"content": "Barcelona presse au 98e centile (fiche lue)."}, "m", 5)],
            tools={"trouver": mock.Mock(return_value={"joueurs": [], "clubs": [{"id": "t1", "nom": "Barcelona"}]}),
                   "fiche_club": mock.Mock(return_value={"id": "t1", "nom": "Barcelona"})},
            dataset=SimpleNamespace(players={}, clubs={"t1": club}))
        self.assertEqual(result["answer"], "Barcelona presse au 98e centile (fiche lue).")
        self.assertTrue(any(step.startswith("Vérification") for step in result["steps"]))

    def test_homonyms_keep_the_player_the_model_consulted(self):
        cited = {
            "a": {"id": "a", "name": "Vítinha", "kind": "player"},
            "b": {"id": "b", "name": "Vitinha", "kind": "player"},
            "c": {"id": "c", "name": "Tygo Land", "kind": "player"},
            "d": {"id": "d", "name": "Absent", "kind": "player"},
        }
        links = assistant._links(cited, {"b"}, "Comme **Vitinha** : Tygo Land.")
        self.assertEqual([link["id"] for link in links], ["b", "c"])

    def test_tool_errors_are_returned_to_the_model(self):
        result, _ = assistant.run_tool("inconnu", "{}")
        self.assertIn("erreur", result)
        result, _ = assistant.run_tool("trouver", "{pas du json")
        self.assertIn("erreur", result)


if __name__ == "__main__":
    unittest.main()
