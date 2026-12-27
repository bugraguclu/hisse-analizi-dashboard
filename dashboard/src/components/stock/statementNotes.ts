import type { Locale } from "@/lib/i18n";
import type { StatementNote } from "./types";

/** Notes of `note_codes` in src/adapters/fundamentals_statements.py; the Turkish text comes from the server. */
const TEXT: Record<string, Record<Exclude<Locale, "tr">, string>> = {
  ias29_quarters: {
    en: "Inflation accounting (IAS 29): single-quarter amounts are the company's own three-month columns; in Q2 and Q3 the earlier year-to-date amount is brought to the quarter end with CPI before it is subtracted, and Q4 = full year − nine months.",
    fr: "Comptabilité d'hyperinflation (IAS 29) : les montants trimestriels sont les colonnes de trois mois de la société ; aux T2 et T3, le cumul antérieur est ramené à la fin du trimestre par l'IPC avant d'être soustrait, et T4 = année − neuf mois.",
  },
  interim_restated: {
    en: "Prior-year interim columns that İş Yatırım restated for inflation (IAS 29) were converted back to the amounts first published.",
    fr: "Les colonnes intermédiaires de l'année précédente, retraitées par İş Yatırım pour l'inflation (IAS 29), ont été reconverties aux montants publiés à l'origine.",
  },
  unknown_restated: {
    en: "Restated İş Yatırım periods whose first published amounts are unknown are not shown: {periods}.",
    fr: "Les périodes retraitées d'İş Yatırım dont les montants d'origine sont inconnus ne sont pas affichées : {periods}.",
  },
  represented: {
    en: "{periods}: the company re-presented the net profit of the comparative period; the parent's share comes from the balance sheet first published, other net profit lines are left empty.",
    fr: "{periods} : la société a présenté à nouveau le résultat net de la période comparative ; la part du groupe provient du bilan publié à l'origine, les autres lignes de résultat net restent vides.",
  },
  interim_added: {
    en: "Interim periods missing from the KAP summary were added from İş Yatırım (first published values).",
    fr: "Les périodes intermédiaires absentes du résumé KAP ont été ajoutées depuis İş Yatırım (valeurs publiées à l'origine).",
  },
  kap_unavailable: {
    en: "The KAP summary could not be loaded; İş Yatırım data is shown (year-end columns may be restated for inflation).",
    fr: "Le résumé KAP n'a pas pu être chargé ; les données d'İş Yatırım sont affichées (les colonnes de fin d'année peuvent être retraitées de l'inflation).",
  },
  year_end_converted: {
    en: "Year-end columns were converted to the amounts first published on KAP (inflation restatement factor).",
    fr: "Les colonnes de fin d'année ont été converties aux montants publiés à l'origine sur KAP (coefficient de retraitement de l'inflation).",
  },
};

/** The note in the reader's language; a note without a known code stays as the server wrote it. */
export function statementNoteText(note: StatementNote, locale: Locale): string {
  if (locale === "tr" || !note.code || !Object.hasOwn(TEXT, note.code)) return note.text;
  return TEXT[note.code][locale].replace("{periods}", note.periods ?? "");
}
