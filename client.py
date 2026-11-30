import json
import sys

import service


def request(token, action, text=None):
    return service.handle(token, action, text)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[2] == "detect":
        text = open(sys.argv[3], encoding="utf-8").read()
        print(json.dumps(request(sys.argv[1], "detect", text)))
    elif len(sys.argv) == 3 and sys.argv[2] == "log":
        print(json.dumps(request(sys.argv[1], "log"), indent=2))
    else:
        sys.exit("Usage: python client.py TOKEN detect FILE | python client.py TOKEN log")
