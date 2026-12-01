import unittest

from jobassist.tailor import TailorError, load_posting, tailor, term_found

ROLE = {
    "candidate_terms": ["docker", "java"],
    "keywords": {"must_have": ["aws", "terraform"], "nice_to_have": ["go"], "soft_skills": []},
    "aliases": {"kubernetes": ["k8s"]},
}
RESUME = {
    "skills": {"Cloud": ["Docker", "AWS"]},
    "experience": [{"company": "X", "title": "Eng", "dates": "2025", "bullets": [
        "Wrote Java services",
        {"variants": ["Built a network", "Built an AWS network in Terraform"]},
    ]}],
    "projects": [],
}


class TailorTests(unittest.TestCase):
    def test_whole_word_match(self):
        self.assertTrue(term_found("go", "write go code"))
        self.assertFalse(term_found("go", "google cloud"))

    def test_best_match_moves_to_top_and_picks_variant(self):
        result = tailor(RESUME, ROLE, {"title": "", "description": "AWS and Terraform"})
        self.assertEqual(result["resume"]["experience"][0]["bullets"][0],
                         "Built an AWS network in Terraform")

    def test_gaps_are_reported_not_added(self):
        result = tailor(RESUME, ROLE, {"title": "", "description": "AWS and Go"})
        self.assertIn("go", result["gaps"])
        text = str(result["resume"]).lower()
        self.assertFalse(term_found("go", text))

    def test_skills_reordered(self):
        result = tailor(RESUME, ROLE, {"title": "", "description": "aws"})
        self.assertEqual(result["resume"]["skills"]["Cloud"][0], "AWS")

    def test_missing_posting_file_rejected(self):
        with self.assertRaises(TailorError):
            load_posting("does-not-exist.json")


if __name__ == "__main__":
    unittest.main()
