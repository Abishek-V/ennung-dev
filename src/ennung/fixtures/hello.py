"""A tiny file for VS Code tests: `open hello.py at line 12`, Format Document, and so on."""


def greet(name: str) -> str:
    return f"Hello, {name}!"


def add(a: int, b: int) -> int:
    return a + b


def main() -> None:
    print(greet("EnNunG"))  # line 12
    print(add(2, 3))


if __name__ == "__main__":
    main()
