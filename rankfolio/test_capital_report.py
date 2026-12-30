import unittest
from order_results import summarize,completed

def order(oid,side,prices,at,entry="1",status="FILLED"):
    return dict(orderId=oid,entryOrderId=entry,legs=[dict(symbol="ABC",side=side)],
                strategy="V2",type="LIMIT" if side=="SELL" else "MARKET",limit=100,
                filled=len(prices),status=status,fills=[dict(price=p,quantity=1,at=at) for p in prices])

def tx(oid,price,net,qty=1):
    return dict(activityId=oid,netAmount=net,transferItems=[
        dict(instrument=dict(assetType="EQUITY",symbol="ABC"),amount=qty,price=price)])

class CapitalReport(unittest.TestCase):
    def setUp(self):
        self.buy=order("1","BUY",[100,99],"2026-12-18T16:00:00Z")
        self.sell=order("2","SELL",[101,102],"2026-12-22T16:00:00Z")
    def test_multiple_fills_gross(self):
        row=summarize([self.buy,self.sell],{})
        self.assertEqual(row["grossCost"],199)
        self.assertIsNone(row["netCost"])
        self.assertEqual(row["gross"],4)
        self.assertAlmostEqual(row["grossPct"],400/199)
        self.assertEqual(row["exitFill"],"2026-12-22T16:00:00Z")
    def test_verified_net_cost_with_purchase_and_sell_fees(self):
        amounts={"1":[tx("a",99.5,-199.10,2)],"2":[tx("b",101.5,202.98,2)]}
        row=summarize([self.buy,self.sell],amounts)
        self.assertEqual(row["grossCost"],199)
        self.assertEqual(row["netCost"],199.10)
        self.assertEqual(row["net"],3.88)
        self.assertAlmostEqual(row["netPct"],388/199.10)
    def test_unverified_net_not_estimated(self):
        row=summarize([self.buy,self.sell],{"1":[tx("a",99.5,-199.10,2)]})
        self.assertIsNone(row["netCost"])
        self.assertEqual(row["grossCost"],199)
    def test_partial_not_counted(self):
        partial=order("2","SELL",[102],"2026-12-22T16:00:00Z")
        self.assertEqual(completed([self.buy,partial],{}),[])
    def test_distinct_round_trips(self):
        b=order("3","BUY",[100],"2026-12-23T15:00:00Z",entry="3")
        s=order("4","SELL",[101],"2026-12-23T16:00:00Z",entry="3")
        rows=completed([self.buy,self.sell,b,s],{})
        self.assertEqual(len(rows),2)
        self.assertEqual(sum(r["grossCost"] for r in rows),299)

if __name__=="__main__":unittest.main()
