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
