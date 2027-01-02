"""The parts added to the prompt for one message stay within one total cap."""
import unittest
from unittest import mock

from app.core import engine as engine_module
from test_reasoning import make_engine, reply


class BudgetTests(unittest.TestCase):

    def system_for(self, **sizes):
        engine = make_engine()
        targets = {"shape": engine_module.comprehend.__name__ + ".hint",
                   "practised": engine_module.wiki_practice.__name__ + ".context_for",
                   "noted": engine_module.learned.__name__ + ".prompt_block",
                   "shown": engine_module.examples.__name__ + ".hint"}
        patches = [mock.patch(targets[name], return_value=name[0].upper() * sizes.get(name, 0)) for name in targets]
        patches.append(mock.patch.object(engine_module.requests, "post", return_value=reply("Fine.")))
        started = [patch.start() for patch in patches]
        self.addCleanup(mock.patch.stopall)
        engine.respond("please tell me something about the moon")
        return started[-1].call_args.kwargs["json"]["messages"][0]["content"]

    def test_what_does_not_fit_is_left_out(self):
        system = self.system_for(shape=200, practised=450, shown=300)
        self.assertIn("S" * 200, system)
        self.assertIn("P" * 450, system)
        self.assertNotIn("S" * 300, system)


if __name__ == "__main__":
    unittest.main()
