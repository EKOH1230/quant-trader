"""测试 Trading212 API 连接"""
from broker import Trading212

broker = Trading212()

print("\n--- 账户信息 ---")
cash = broker.get_account_summary()
print(cash)

print("\n--- 当前持仓 ---")
positions = broker.get_positions()
print(positions if positions else "无持仓")

print("\n连接正常！")
