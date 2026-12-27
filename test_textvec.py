"""文本向量器的测试：形状、确定性、存取、以及"确实分得开"。"""

import unittest

import numpy as np

from narrative import textvec

CORPUS = [
    "小林把水瓶放进柜子里，转身去关灯。",
    "甲喝下水，口渴缓解了。",
    "客人说钥匙掉在店里了，小林绕到货架后面去找。",
    "操场上的两道影子撞出火星，暗处有目光转了过来。",
    "樱系着围裙在厨房里忙，轻声叫了句前辈。",
    "远坂凛在客厅布下召唤阵，红衣人影砸穿了窗户。",
]


class TextVectorTests(unittest.TestCase):
    def test_shapes_and_norms(self):
        vector = textvec.TextVectorizer(dim=8, min_df=1).fit(CORPUS)
        out = vector.transform(CORPUS)
        self.assertEqual(out.shape[0], len(CORPUS))
        norms = np.linalg.norm(out, axis=1)
        self.assertTrue(np.allclose(norms, 1.0, atol=1e-6))

    def test_deterministic(self):
        a = textvec.TextVectorizer(dim=8, min_df=1).fit(CORPUS).transform(CORPUS)
        b = textvec.TextVectorizer(dim=8, min_df=1).fit(CORPUS).transform(CORPUS)
        np.testing.assert_allclose(a, b)

    def test_save_and_load_round_trip(self):
        import os
        import tempfile

        vector = textvec.TextVectorizer(dim=8, min_df=1).fit(CORPUS)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "vec.npz")
            vector.save(path)
            again = textvec.TextVectorizer.load(path)
        np.testing.assert_allclose(vector.transform(CORPUS), again.transform(CORPUS))

    def test_related_texts_are_closer_than_unrelated(self):
        vector = textvec.TextVectorizer(dim=16, min_df=1).fit(CORPUS)
        rows = vector.transform(CORPUS)
        same = float(rows[0] @ rows[0])
        near = float(rows[0] @ textvec.TextVectorizer(dim=16, min_df=1)
                     .fit(CORPUS).transform(["小林把水瓶放进柜子，然后去关灯。"])[0])
        far = float(rows[0] @ rows[3])
        self.assertGreater(same, near)
        self.assertGreater(near, far)

    def test_unseen_text_is_zero(self):
        vector = textvec.TextVectorizer(dim=8, min_df=1).fit(CORPUS)
        out = vector.transform(["完全没关系的另一段文字内容"])
        self.assertAlmostEqual(float(np.abs(out).sum()), 0.0)

    def test_pairwise_cosine_diagnostic(self):
        vector = textvec.TextVectorizer(dim=16, min_df=1).fit(CORPUS)
        self.assertLess(textvec.mean_pairwise_cosine(vector.transform(CORPUS)), 0.9)


if __name__ == "__main__":
    unittest.main()
