import datetime as dt
from pathlib import Path
import random
import tempfile
import unittest

from factor_lab import fit, ols, prices, table

class Tests(unittest.TestCase):
    def test_monthly_percent_conversion_and_missing(self):
        d=table("notes\n,Mkt-RF,SMB,HML,RF\n202001,2,-99.99,-999,0.1\n\n2020,99,99,99,99\n","Mkt-RF")
        self.assertEqual(set(d),{"2020-01"})
        self.assertEqual(d["2020-01"],{"Mkt-RF":0.02,"SMB":None,"HML":None,"RF":0.001})

    def test_selects_value_weighted_only(self):
        s=("Average Value Weighted Returns -- Monthly\n,SMALL LoBM,SMALL HiBM\n202001,1,2\n\n"
           "Average Equal Weighted Returns -- Monthly\n,SMALL LoBM,SMALL HiBM\n202001,5,6")
        self.assertEqual(table(s,"SMALL LoBM","Average Value Weighted Returns -- Monthly")["2020-01"]["SMALL HiBM"],0.02)

    def test_rejects_duplicate_research_months(self):
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            table(",Mom\n202001,1\n202001,2","Mom")

    def test_recovers_exact_qr_coefficients(self):
        x=[[1,1,1],[1,-1,1],[1,1,-1],[1,-1,-1]]
        y=[5,1,11,7]
        for actual,expected in zip(ols(x,y),[6,2,-3],strict=True):
            self.assertAlmostEqual(actual,expected,places=12)

    def test_rank_deficient_model_rejected(self):
        with self.assertRaisesRegex(ValueError,"linearly dependent"):
            ols([[1,1],[1,1],[1,1]],[0,1,2])

    def test_prices_drop_partial_final_month_and_do_not_bridge_gaps(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"p.csv"
            p.write_text("Date,Close,Adj Close\n2023-01-31,90,100\n2023-02-28,99,110\n"
                         "2023-04-28,110,120\n2023-05-31,130,132\n2023-06-01,150,155")
            got=prices(p)
            self.assertEqual(set(got),{"2023-02","2023-05"})
            self.assertAlmostEqual(got["2023-02"],.1)
            self.assertAlmostEqual(got["2023-05"],.1)

    def test_unadjusted_column_requires_opt_in(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"p.csv"
            p.write_text("Date,Close\n2023-01-31,10\n2023-02-28,11\n2023-03-01,12")
            with self.assertRaisesRegex(ValueError,"Adj Close"): prices(p)
            self.assertAlmostEqual(prices(p,True)["2023-02"],.1)

    def test_holdout_changes_do_not_refit(self):
        factor={};mom={};asset={}
        rng=random.Random(12)
        for n in range(48):
            k=f"{2020+n//12:04d}-{n%12+1:02d}"
            a,b,c,m=(rng.uniform(-.05,.05) for _ in range(4))
            factor[k]={"Mkt-RF":a,"SMB":b,"HML":c,"RF":.002}
            mom[k]={"Mom":m}
            asset[k]=.001+1.15*a+.1*b+.2*c+.3*m+.002
        first=fit(factor,mom,asset,"2020-01","2023-12","2023-01")
        for k in asset:
            if k>="2023-01": asset[k]+=.1
        another=fit(factor,mom,asset,"2020-01","2023-12","2023-01")
        self.assertEqual(first["coefficients"],another["coefficients"])
        self.assertEqual(first["training"]["months"],36)
        self.assertEqual(another["held_out"]["months"],12)
        self.assertAlmostEqual(another["held_out"]["rmse_pct"],10,places=9)

if __name__=="__main__":unittest.main()
