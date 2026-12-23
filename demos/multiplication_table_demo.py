"""九九乘法表演示程序。"""


def generate_multiplication_table() -> str:
    """生成下三角九九乘法表，同行表达式以制表符分隔。"""
    rows = []
    for n in range(1, 10):
        row = "\t".join(f"{i} × {n} = {i * n}" for i in range(1, n + 1))
        rows.append(row)
    return "\n".join(rows)


def main() -> None:
    """打印完整的九九乘法表。"""
    print(generate_multiplication_table())


if __name__ == "__main__":
    main()
