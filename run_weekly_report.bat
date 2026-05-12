@echo off
cd /d D:\quant_trader
python report.py --weekly >> D:\quant_trader\logs\trade_log.txt 2>&1
