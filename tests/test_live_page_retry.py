import io,pathlib,sys,unittest
from unittest.mock import patch
from urllib.error import HTTPError
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
import verify_tcc_exact_pages_readonly as live
class LivePageRetry(unittest.TestCase):
    def read(self,*answers):
        calls=[];answers=list(answers)
        def fake(url,timeout):
            calls.append(url);a=answers.pop(0)
            if isinstance(a,int):raise HTTPError(url,a,"",{},None)
            return io.BytesIO(a)
        with patch.object(live,"urlopen",fake):
            try:return live.bytes_url("https://x/","manifest.json",(0,0)),len(calls)
            except HTTPError as error:return error.code,len(calls)
    def test_only_a_passing_server_error_is_asked_again(self):
        self.assertEqual(self.read(503,502,b"ok"),(b"ok",3))
        self.assertEqual(self.read(503,503,503),(503,3))
        self.assertEqual(self.read(404),(404,1))
if __name__=="__main__":unittest.main()
