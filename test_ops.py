import unittest
import gsc_ops as ops


class Reports(unittest.TestCase):
    def test_cohort(self):
        pairs = [[str(i), str(i+50)] for i in range(50)]
        data = dict(commit="deadbee", days=14, pairs=pairs, overlap=False,
                    pages={str(i): [100,110,140 if i < 50 else 120] for i in range(100)})
        self.assertEqual(ops.cohort(data)["bootstrap95"], [20,20])
        data["pages"]["0"][0] = 70
        self.assertIn("pretrend", ops.cohort(data)["reasons"])
        del data["pages"]["0"]
        self.assertNotIn("clicks_per_pair", ops.cohort(data))
        with self.assertRaises(ValueError):
            ops.cohort(dict(data, pairs=pairs*2))

    def test_routes(self):
        url = "https://example.org/news"
        for fw, source in [("next","app/news/page.tsx"),("nuxt","pages/news.vue"),("astro","src/pages/news.astro")]:
            data = dict(framework=fw, files=[source], pages={url:"news.html"})
            self.assertEqual(ops.routes(data)["sources"]["news.html"], source)
        for fw in ("react","wordpress","flutter","laravel"):
            data.update(framework=fw)
            self.assertEqual(ops.routes(data)["unknown"], [url])
            self.assertEqual(ops.routes(dict(data,manifest={url:source}))["by_url"][url],source)

    def test_analytics(self):
        from unittest.mock import MagicMock
        service = MagicMock()
        run = service.properties.return_value.runReport
        run.return_value.execute.return_value = {"rowCount":30000,"rows":[
            {"dimensionValues":[{"value":"/"}],"metricValues":[{"value":"2"},{"value":"3"}]}]}
        data = dict(origin="https://example.org", start="2026-01-01", end="2026-01-28")
        result = ops.fetch_analytics(data,service,"123")
        self.assertTrue(result["coverage"]["capped"])
        self.assertEqual(result["pages"]["https://example.org/"]["events_per_session"],1.5)
        self.assertIn("Organic Search", str(run.call_args))
        self.assertEqual(ops.analytics(dict(data, rows=[["/?secret",2,3]]))["pages"],{})

    def test_bulk(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            csv = Path(tmp)/"in.csv"
            url = "https://example.org/"
            data = dict(csv=str(csv), through="2026-01-31", pages={url:"index.html"})
            csv.write_text("url,clicks\n"+(url+",2\n")*25001 + url+"x,4\n")
            result = ops.bulk(data)
            self.assertEqual(result["weights"]["index.html"],50002)
            self.assertEqual(result["unmatched_clicks"],4)
            csv.write_text("url,clicks\n"+url+",-1\n")
            with self.assertRaises(ValueError):
                ops.bulk(data)

    def test_alerts(self):
        data = dict(through="2026-01-29", clicks={"2026-01-"+d:100 for d in ("01","08","15","22")})
        self.assertEqual(ops.alerts(data)["alerts"],["insufficient_history"])
        data["clicks"][data["through"]] = 56
        data["review"] = {"blocking":2}
        self.assertEqual(ops.alerts(data)["alerts"],["traffic_drop","blocking_regression"])
