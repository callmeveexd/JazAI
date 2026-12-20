
import tempfile, unittest
from pathlib import Path
from app.core.knowledge_library import KnowledgeLibrary

class KnowledgeLibraryTests(unittest.TestCase):
    def test_insert_search_and_unverified(self):
        with tempfile.TemporaryDirectory() as folder:
            lib=KnowledgeLibrary(Path(folder)/"test.sqlite3")
            sid=lib.add_source("test","Test Source","https://example.test")
            lib.add_document(sid,"a1","Local AI","JazAI uses SQLite full text retrieval.")
            result=lib.search("SQLite retrieval")
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]["verification_status"],"unverified")
            self.assertEqual(result[0]["source_title"],"Test Source")
    def test_empty_search(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(KnowledgeLibrary(Path(folder)/"x.sqlite3").search(""),[])
if __name__=="__main__": unittest.main()
