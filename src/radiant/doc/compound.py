from radiant.doc.binary import number, numbers

HEADER_FAT = slice(76, 512)
"""分配表自己占了哪些扇区, 文件头里只放得下前 109 个"""

FREE = 0xFFFFFFFA
"""从这里起的编号有特殊含义, 不是扇区"""


def streams(data: bytes, wanted: set[str]) -> dict[str, bytes]:
    """旧版 Office 文件像一个小磁盘, 这里取出根目录下要用的几个文件, 不进子目录。名字不分大小写, 一律用小写"""

    sector, small_sector = 1 << data[30], 1 << data[32]
    directory, _, small_limit, small_fat, _, more_fat, _ = numbers(data[48:76])

    def read(places: list[int]) -> bytes:
        if places and places == [*range(places[0], places[0] + len(places))]:  # 大多连着放, 一次取走
            return data[(places[0] + 1) * sector : (places[-1] + 2) * sector]
        return b"".join(data[(n + 1) * sector : (n + 2) * sector] for n in places)

    fat_places = list(numbers(data[HEADER_FAT]))
    while more_fat < FREE and len(fat_places) < len(data) // sector:  # 坏文件里可能绕圈
        *more, more_fat = numbers(read([more_fat]))
        fat_places += more
    fat = numbers(read([n for n in fat_places if n < FREE]))

    entries = read(chain(fat, directory))
    small_chains = numbers(read(chain(fat, small_fat)))
    small = read(chain(fat, number(entries[116:120])))  # 小文件挤在一起, 存成根目录自己的内容

    places = {}
    waiting = {number(entries[76:80])}
    unread = set(range(len(entries) // 128))
    while waiting:  # 同一目录下的文件排成一棵树
        n = waiting.pop()
        if n not in unread:
            continue
        unread.remove(n)
        entry = entries[n * 128 : n * 128 + 128]
        waiting.update(numbers(entry[68:76]))
        name = entry[: number(entry[64:66])].decode("utf-16-le").rstrip("\0")
        places[name.lower()] = numbers(entry[116:124])

    files = {}
    for name in wanted & places.keys():
        start, size = places[name]
        if size < small_limit:
            content = b"".join(small[n * small_sector : (n + 1) * small_sector] for n in chain(small_chains, start))
        else:
            content = read(chain(fat, start))
        files[name] = content[:size]
    return files


def chain(table: tuple[int, ...], start: int) -> list[int]:
    """一个文件依次占了哪些扇区, 表里写着每个扇区的下一个。坏文件里绕回走过的就到此为止"""

    path: dict[int, None] = {}
    while start < len(table) and start not in path:
        path[start] = None
        start = table[start]
    return [*path]
