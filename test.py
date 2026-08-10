import pprint


def outer(arr, k):
    result = []

    def func(start = 0, current = list()):
        if len(current) == k:
            result.append(current.copy())
            return

        for i in range(start, len(arr)):
            current.append(arr[i])
            func(i + 1, current)
            current.pop()

    func()
    return result


pprint.pprint(outer([0] * 4, 3))
