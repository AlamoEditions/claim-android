from pathlib import Path
import hashlib, json, zipfile, struct, sys, zlib
here=Path(__file__).resolve().parent
def sha(data):
    return hashlib.sha256(data).hexdigest()
def unpack(base, patch, meta):
    if sha(base)!=meta["base"] or sha(patch)!=meta["literals"]:
        raise ValueError("Source binaire inattendue")
    raw=zlib.decompress(patch)
    result=b"".join((base if kind=="B" else raw)[offset:offset+size] for kind,offset,size in meta["ranges"])
    if sha(result)!=meta["target"]:
        raise ValueError("Fichier reconstruit invalide")
    return result
def entries(path,data):
    with zipfile.ZipFile(path) as archive:
        for zi in sorted(archive.infolist(),key=lambda z:z.header_offset):
            pos=zi.header_offset
            nl,xl=struct.unpack_from("<HH",data,pos+26)
            yield pos+30+nl+xl,zi.compress_size
def encode(old,new):
    base,target=old.read_bytes(),new.read_bytes()
    assert sha(base)=="ab20b52f3e256982cd861b14c9540e9e684e18b32d7d7d17fe7ad854a2ecb406"
    assert sha(target)=="fdead9459f3b60eea97393afeb2a3aa14a3c2927efe18241add752f390a3f6d3"
    catalog={sha(base[p:p+n]):p for p,n in entries(old,base)}
    literals=bytearray();ranges=[]
    def literal(pos,end):
        if end>pos:
            ranges.append(["L",len(literals),end-pos])
            literals.extend(target[pos:end])
    cursor=0
    for pos,n in entries(new,target):
        literal(cursor,pos)
        oldpos=catalog.get(sha(target[pos:pos+n]))
        if n>0:
            if oldpos is None: literal(pos,pos+n)
            else: ranges.append(["B",oldpos,n])
        cursor=pos+n
    literal(cursor,len(target))
    patch=zlib.compress(literals,9)
    meta={"base":sha(base),"literals":sha(patch),"target":sha(target),"ranges":ranges}
    assert unpack(base,patch,meta)==target
    (here/"apk.patch").write_bytes(patch)
    (here/"apk.json").write_text(json.dumps(meta,separators=(",",":"))+"\n",encoding="utf-8")
    print("APK reconstitué et vérifié",len(patch),len(target),sha(target))
if __name__=="__main__":
    encode(Path(sys.argv[1]),Path(sys.argv[2]))
