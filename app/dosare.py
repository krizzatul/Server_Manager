"""eSurvey Dosare: tracker-ul firmei (dosare OCPI, programări, evidența lucrărilor și numere CP, RGI), pe portul 8700.

Aplicație separată, ca eSurvey AI Hub: conturi proprii, date în data\\dosare.db. Panoul o instalează și o actualizează
din GitHub, o repornește dacă se oprește, o pune online prin Caddy. Copiile de siguranță și le face singură
(Administrare → Copii de siguranță); panoul restaurează doar datele ei din copiile vechi ale setărilor.
"""
from .companion import AppError, Companion, register

APP = register(Companion(
    key="dosare", name="eSurvey Dosare", short="Dosare",
    candidates=[r"C:\eSurveyDosare", r"D:\eSurveyDosare", r"C:\ESRV-DOSARE", r"D:\ESRV-DOSARE"],
    task="eSurveyDosare", port=8700, repo="krizzatul/ESRV-DOSARE", install_dir=r"C:\eSurveyDosare",
    env="DOSARE", suggest="ocpi", min_public="1.0.0"))

__all__ = ["APP", "AppError"]
