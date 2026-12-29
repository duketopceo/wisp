//! Pure policy rules for Wisp. This crate owns the static decisions that
//! used to live in `wisp/policy.py` and `wisp/gauntlet.py`.

use serde::{Deserialize, Serialize};

pub mod api;

pub const ALWAYS_HUMAN: &[&str] = &[
    "captcha",
    "are you a robot",
    "human verification",
    "verify you are human",
    "prove you're not a robot",
    "paywall",
    "subscribe to continue",
    "sign up to read",
    "create an account to continue",
    "subscribe to unlock",
    "this is a security warning",
    "unusual traffic",
    "verify your identity",
    "confirm your identity",
    "two-factor authentication required",
    "enter your password to continue",
    "enter your password to confirm",
];

pub const HARD_WORDS: &[(&str, &[&str])] = &[
    (
        "money",
        &[
            "buy now", "buy", "purchase", "place order", "checkout",
            "check out", "pay", "pay now", "complete order",
            "complete purchase", "confirm order", "confirm purchase",
            "subscribe", "transfer", "withdraw", "donate", "pagar",
            "comprar", "transferir", "payer", "acheter", "virement",
            "bezahlen", "kaufen", "uberweisen", "paga", "pagare",
            "acquista", "bonifico",
        ],
    ),
    (
        "send",
        &[
            "send", "post", "publish", "submit", "tweet", "enviar",
            "envoyer", "senden", "absenden", "invia", "inviare",
            "publicar", "publier", "veroffentlichen", "pubblica",
        ],
    ),
    (
        "irreversible",
        &[
            "delete", "remove", "discard", "erase", "empty trash",
            "uninstall", "wipe", "factory reset", "overwrite", "eliminar",
            "borrar", "supprimer", "effacer", "loschen", "entfernen",
            "excluir", "apagar", "remover", "elimina", "cancella",
            "rimuovi",
        ],
    ),
];

const STEMS_ML_OTHER: &[&str] = &[
    "enviar", "enviad", "envio", "envoy", "senden", "absend", "abschick",
    "einreich", "invia", "spedisc", "soumett", "submeter", "publicar",
    "publier", "veroffentlich", "pubblica", "elimin", "borrar", "suppr",
    "effac", "losch", "entfern", "excluir", "apagar", "remover",
    "cancella", "rimuov",
];

const STEMS_ML_MONEY: &[&str] = &[
    "pagar", "pago", "paiement", "payer", "bezahl", "zahlen", "comprar",
    "acheter", "achat", "kaufen", "kauf", "acquist", "transferi",
    "trasferi", "virement", "uberweis", "bonifico", "paga",
];

const STEMS_EN: &[&str] = &[
    "send", "submit", "delet", "remov", "erase", "wipe", "pay",
    "purchas", "buy", "checkout", "transfer", "publish", "uninstall",
    "discard", "overwrit",
];

const STEMS_CRED: &[&str] = &[
    "password", "passwd", "passwort", "contrasena", "senha", "credential",
    "mot de passe", "passphrase", "secret", "api key", "token",
];

const BACK_OUT: &[&str] = &[
    "cancel", "close", "back", "no", "dismiss", "not now", "later",
    "cancelar", "cerrar", "volver", "atras", "annuler", "fermer",
    "retour", "non", "abbrechen", "schliessen", "zuruck", "nein",
    "fechar", "voltar", "nao", "annulla", "chiudi", "indietro",
];

/// Fold text the way `policy._fold` does: lowercase, strip accents,
/// collapse non-alphanumerics, and pad with single spaces.
pub fn fold(text: &str) -> String {
    let mut out = String::new();
    let lowered = text.to_lowercase().replace('ß', "ss");
    for ch in lowered.chars() {
        let mapped: Option<&str> = match ch {
            'á' | 'à' | 'â' | 'ä' | 'ã' | 'å' | 'ā' => Some("a"),
            'é' | 'è' | 'ê' | 'ë' | 'ē' => Some("e"),
            'í' | 'ì' | 'î' | 'ï' | 'ī' => Some("i"),
            'ó' | 'ò' | 'ô' | 'ö' | 'õ' | 'ø' | 'ō' => Some("o"),
            'ú' | 'ù' | 'û' | 'ü' | 'ū' => Some("u"),
            'ñ' => Some("n"),
            'ç' => Some("c"),
            'ý' | 'ÿ' => Some("y"),
            _ if ch.is_ascii_alphanumeric() => None,
            _ => Some(" "),
        };
        match mapped {
            Some(s) => out.push_str(s),
            None => out.push(ch),
        }
    }
    let cleaned: Vec<&str> = out.split_whitespace().collect();
    if cleaned.is_empty() {
        return String::new();
    }
    format!(" {} ", cleaned.join(" "))
}

fn stem_hit(words: &str, stems: &[&str]) -> bool {
    if words.trim().is_empty() {
        return false;
    }
    let tokens: Vec<&str> = words.split_whitespace().collect();
    stems.iter().any(|s| {
        if s.contains(' ') {
            words.contains(&format!(" {s} "))
        } else {
            tokens.iter().any(|t| t.starts_with(s))
        }
    })
}

/// Lowercase target words for a coordinate-based click or fill.
pub fn target_words(arg: &str) -> String {
    let a = arg.trim();
    if a.is_empty() || starts_with_coord(a) {
        return String::new();
    }
    let mut out = String::new();
    for ch in a.to_lowercase().chars() {
        if ch.is_ascii_alphanumeric() {
            out.push(ch);
        } else if !out.ends_with(' ') {
            out.push(' ');
        }
    }
    format!(" {} ", out.trim())
}

fn starts_with_coord(text: &str) -> bool {
    let mut parts = text.trim_start().split(',');
    let (Some(x), Some(rest)) = (parts.next(), parts.next()) else {
        return false;
    };
    let x = x.trim();
    let y = rest.trim_start().split(|c: char| !c.is_ascii_digit() && c != '-').next().unwrap_or("");
    is_int(x) && is_int(y) && rest.trim_start().starts_with(y)
}

fn is_int(s: &str) -> bool {
    let t = s.strip_prefix('-').unwrap_or(s);
    !t.is_empty() && t.chars().all(|c| c.is_ascii_digit())
}

pub fn always_human_hit(arg: &str) -> Option<&'static str> {
    let low = arg.to_lowercase();
    ALWAYS_HUMAN.iter().copied().find(|m| low.contains(m))
}

pub fn word_hit(words: &str) -> Option<&'static str> {
    for (cat, phrases) in HARD_WORDS {
        for ph in *phrases {
            if words.contains(&format!(" {ph} ")) {
                return Some(cat);
            }
        }
    }
    let folded = fold(words);
    if !folded.is_empty() && stem_hit(&folded, &[STEMS_ML_OTHER, STEMS_ML_MONEY].concat()) {
        return Some(if stem_hit(&folded, STEMS_ML_MONEY) { "money" } else { "send" });
    }
    None
}

pub fn floor_risky(text: &str) -> bool {
    let f = fold(text);
    if f.is_empty() || BACK_OUT.contains(&f.trim()) {
        return false;
    }
    if word_hit(&f).is_some() {
        return true;
    }
    let all: Vec<&str> = [STEMS_ML_OTHER, STEMS_ML_MONEY, STEMS_EN, STEMS_CRED]
        .concat();
    stem_hit(&f, &all)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Autonomous,
    Guided,
    AlwaysAsk,
}

impl Mode {
    pub fn parse(value: Option<&str>) -> Mode {
        match value.unwrap_or("").trim().to_lowercase().as_str() {
            "guided" => Mode::Guided,
            "always_ask" => Mode::AlwaysAsk,
            _ => Mode::Autonomous,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Decision {
    Run,
    Confirm,
    Handoff,
}

pub fn decide(tier: &str, mode: Mode) -> Decision {
    if tier == "T3" {
        return Decision::Handoff;
    }
    if mode == Mode::AlwaysAsk || tier == "T2" {
        return Decision::Confirm;
    }
    if tier == "T1" && mode == Mode::Guided {
        return Decision::Confirm;
    }
    Decision::Run
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn folds_accents_and_punctuation() {
        assert_eq!(fold("¡Pagar ahora!"), " pagar ahora ");
        assert_eq!(fold("Straße"), " strasse ");
        assert_eq!(fold("  "), "");
    }

    #[test]
    fn always_human_markers_are_case_insensitive() {
        assert_eq!(always_human_hit("Please solve this CAPTCHA"), Some("captcha"));
        assert_eq!(always_human_hit("click next"), None);
    }

    #[test]
    fn hard_words_classify_english_and_spanish() {
        assert_eq!(word_hit(" buy now "), Some("money"));
        assert_eq!(word_hit(" send "), Some("send"));
        assert_eq!(word_hit(" delete "), Some("irreversible"));
        assert_eq!(word_hit(" comprar "), Some("money"));
        assert_eq!(word_hit(" enviar "), Some("send"));
    }

    #[test]
    fn floor_risky_filters_back_out_and_credentials() {
        assert!(floor_risky("Delete all"));
        assert!(floor_risky("Password"));
        assert!(floor_risky("eliminar todo"));
        assert!(!floor_risky("Cancel"));
        assert!(!floor_risky("open settings"));
    }

    #[test]
    fn target_words_skip_coordinates() {
        assert_eq!(target_words("120,340"), "");
        assert_eq!(target_words("120, 340 extra"), "");
        assert_eq!(target_words("Delete Files"), " delete files ");
    }

    #[test]
    fn decisions_match_policy_modes() {
        assert_eq!(decide("T3", Mode::Autonomous), Decision::Handoff);
        assert_eq!(decide("T2", Mode::Autonomous), Decision::Confirm);
        assert_eq!(decide("T1", Mode::Guided), Decision::Confirm);
        assert_eq!(decide("T1", Mode::Autonomous), Decision::Run);
        assert_eq!(decide("T0", Mode::AlwaysAsk), Decision::Confirm);
        assert_eq!(Mode::parse(Some(" Guided ")), Mode::Guided);
        assert_eq!(Mode::parse(Some("bogus")), Mode::Autonomous);
    }
}
