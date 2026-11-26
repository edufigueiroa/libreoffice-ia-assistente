"""Componente UNO do IA Assistente: recebe os comandos do menu (service:br.ia.assistente.Job?comando)."""
import traceback

import unohelper
from com.sun.star.task import XJobExecutor

IMPL_NAME = "br.ia.assistente.Job"


class IAAssistenteJob(unohelper.Base, XJobExecutor):
    def __init__(self, ctx):
        self.ctx = ctx

    def trigger(self, args):
        try:
            from ia_lib import actions
            actions.dispatch(self.ctx, args)
        except Exception as e:
            tb = traceback.format_exc()
            try:
                from ia_lib import actions, ui
                actions.log(self.ctx, tb)
                ui.error(self.ctx, "%s\n\nDetalhes no log (IA > Sobre)." % e)
            except Exception:
                print(tb)


def _panel_factory(ctx):
    from ia_lib import sidebar
    return sidebar.PanelFactory(ctx)


class IAPanelFactory(unohelper.Base):
    """Fábrica do painel da barra lateral (delegada para ia_lib.sidebar)."""
    def __new__(cls, ctx):
        return _panel_factory(ctx)


g_ImplementationHelper = unohelper.ImplementationHelper()
g_ImplementationHelper.addImplementation(IAAssistenteJob, IMPL_NAME, ("com.sun.star.task.Job",))
g_ImplementationHelper.addImplementation(IAPanelFactory, "br.ia.assistente.PanelFactory",
                                         ("com.sun.star.ui.UIElementFactory",))
