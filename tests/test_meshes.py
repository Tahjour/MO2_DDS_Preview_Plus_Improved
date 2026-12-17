import sys, tempfile, unittest, struct, time, zipfile
from pathlib import Path
from contextlib import closing
from test_dds_sources import _write_bsa
from dds_plus.index import Catalog, archives, references
from dds_plus.toc import Directory
from dds_archive import BsaArchive

def nif(tex):
    return b'noise'+struct.pack('<I',len(tex))+tex

class TestMeshIndex(unittest.TestCase):
    def test_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,b=root/'a',root/'b'
            for d in (a,b):
                (d/'meshes').mkdir(parents=True)
            key='textures/house.dds'
            (a/'meshes/a.nif').write_bytes(nif(b'Textures\\House.dds'))
            (b/'meshes/a.nif').write_bytes(nif(b'textures/other.dds'))
            roots=[('A',str(a)),('B',str(b))]
            def update(c,roots):
                c.update(roots,[],lambda s:None,lambda:False)
            with closing(Catalog(root/'db')) as c:
                update(c,roots)
                self.assertEqual(c.lookup(key)[0][-1],0)
                self.assertEqual(c.reads,2)
            with closing(Catalog(root/'db')) as c:
                update(c,roots[::-1])
                self.assertEqual(c.lookup(key)[0][-1],1)
                self.assertEqual(c.reads,0)
                (b/'meshes/a.nif').write_bytes(nif(b'house.dds'))
                update(c,roots)
                self.assertEqual(c.reads,1)
                self.assertEqual(len(c.lookup(key)),2)
                (b/'meshes/a.nif').rename(b/'meshes/a.nif.mohidden')
                update(c,roots)
                self.assertEqual([r[-1] for r in c.lookup(key)],[1,0])
                update(c,roots[:1])
                self.assertEqual(len(c.lookup(key)),1)
    def test_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            key='textures/house.dds'
            for n in ('a','a - Extra','a - Textures','b','disabled'):
                _write_bsa(root/(n+'.bsa'),104,{key:n.encode(),'meshes/x.nif':nif(key.encode())},True)
            packs=archives([('game',tmp)],[],['a.esp','b.esm'])
            self.assertEqual(len(packs),3)
            for i in range(2):
                with closing(Directory(root/'toc')) as d:
                    d.prepare(packs,lambda:False,lambda s:None)
                    self.assertEqual([p.data for p in d.find(key)],[b'b',b'a - Textures',b'a'])
                with closing(Catalog(root/'db')) as c:
                    c.update([],packs,lambda s:None,lambda:False)
                    self.assertEqual([r[-1] for r in c.lookup(key)],[1,0,0])
                    self.assertEqual(c.reads,3 if not i else 0)

    def test_real_bsas(self):
        source=Path(r'D:\Games\!Modding\#SSE_Tools\#MO2_Plugins\modorganizer-preview_nif_source-0.6.0.zip')
        if not source.exists(): self.skipTest('NIF Previewer fixtures unavailable')
        with tempfile.TemporaryDirectory() as tmp,zipfile.ZipFile(source) as z:
            for n in z.namelist():
                if n.endswith('.bsa'):
                    (Path(tmp)/Path(n).name).write_bytes(z.read(n))
            packs=archives([('fixture',tmp)],[],['previewnif_early.esp','previewnif_late.esp'])
            self.assertEqual(len(packs),3)
            for i in range(2):
                start=time.perf_counter()
                with closing(Directory(Path(tmp)/'toc')) as d, closing(Catalog(Path(tmp)/'db')) as c:
                    d.prepare(packs,lambda:False,print)
                    self.assertFalse(d.errors,d.errors)
                    c.update([],packs,lambda s:None,lambda:False)
                    self.assertFalse(c.errors,c.errors)
                    keys=d.db.execute('select distinct name from members').fetchall()
                    self.assertTrue(keys)
                    for key, in keys:
                        self.assertTrue(all(p.data[:4]==b'DDS ' for p in d.find(key)))
                    print('Fixture run',i,len(keys),'DDS paths,',c.reads,'mesh reads,',round((time.perf_counter()-start)*1000,2),'ms')

