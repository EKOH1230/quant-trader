from dotenv import load_dotenv
import os
load_dotenv()
k = os.getenv("T212_API_KEY", "")
print(f"长度: {len(k)}")
print(f"有空格: {' ' in k}")
print(f"有换行: {chr(10) in k or chr(13) in k}")
print(f"前10字节hex: {[hex(ord(c)) for c in k[:10]]}")
print(f"去除空白后长度: {len(k.strip())}")
