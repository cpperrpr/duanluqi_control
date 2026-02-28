def calcSum(data_bytes):
    """计算校验和。"""
    return hex(sum(data_bytes) % 256).upper()[2:].zfill(2)


address_str = '01 00 00 00 00 00'
di = ' 34 34 34 39 33 33 33 33 33 33 33 33 34 35'  
# di = '34 36 34 39'
cmd = f'68 {address_str} 68 1C 0E {di}'

cs = calcSum(bytes.fromhex(cmd))
print(f'FE FE FE FE {cmd} {cs} 16')
# 68 AA AA AA AA AA AA 68 13 00 DF 16
# 15657756660
# feng
# FE FE FE FE 68 01 00 00 00 00 00 68 1C 0E 34 36 34 39 33 33 33 33 33 33 33 33 33 35 D2 16

# liu
# 13346093768

# 15706792645

# 00 00 00 00

# 跳闸 FE FE FE FE 68 01 00 00 00 00 00 68 1C 0E 34 34 34 39 33 33 33 33 33 33 33 33 33 35 D0 16
# 合闸 FE FE FE FE 68 01 00 00 00 00 00 68 1C 0E 34 35 34 39 33 33 33 33 33 33 33 33 33 35 D1 16
# FE FE FE FE 68 01 00 00 00 00 00 68 1C 0E 34 34 34 39 34 35 36 37 33 33 33 33 33 35 DA 16
