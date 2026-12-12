//! The built-in examples and the prompts saved on the service.
use super::*;

impl Client<'_> {
    pub(super) fn saved_prompts(&self) -> Result<Vec<Value>> {
        self.service.ensure(true)?;
        Ok(rows(&self.get("/api/prompts")?["prompts"])?.clone())
    }

    pub(super) fn example(&self, number: &str) -> Result<Value> {
        if number.starts_with('m') {
            return self
                .saved_prompts()?
                .into_iter()
                .find(|r| r["id"] == number)
                .with_context(|| {
                    format!("No saved prompt {number}; `acemusic examples --mine` lists them")
                });
        }
        let values: Vec<Value> = serde_json::from_str(EXAMPLES)?;
        let key = number.parse::<u32>().ok().map(|n| format!("{n:03}"));
        values
            .into_iter()
            .find(|r| key.as_ref().is_some_and(|s| r["id"] == *s))
            .with_context(|| {
                format!("No example {number}; `acemusic examples` lists them (001 to 200)")
            })
    }

    pub(super) fn examples(&self) -> Result<()> {
        let mut values: Vec<Value> = if self.flag("mine") {
            self.saved_prompts()?
        } else {
            serde_json::from_str(EXAMPLES)?
        };
        values.retain(|r| {
            self.option("language").is_none_or(|s| r["language"] == s)
                && self.option("style").is_none_or(|s| {
                    format!("{} {}", string(&r["style"]), string(&r["family"]))
                        .to_lowercase()
                        .contains(&s.to_lowercase())
                })
        });
        let text = if values.is_empty() {
            if self.flag("mine") {
                "No saved prompt matches."
            } else {
                "No example matches."
            }
            .into()
        } else {
            table(
                &[
                    "ID",
                    "LANGUAGE",
                    "STYLE",
                    if self.flag("mine") {
                        "NAME"
                    } else {
                        "DESCRIPTION"
                    },
                ],
                values
                    .iter()
                    .map(|r| {
                        vec![
                            string(&r["id"]).into(),
                            string(&r["language"]).into(),
                            truncate(string(&r["style"]), 24),
                            truncate(
                                string(&r[if self.flag("mine") { "name" } else { "caption" }]),
                                60,
                            )
                            .replace('\n', " "),
                        ]
                    })
                    .collect(),
            )
        };
        self.emit(&json!(values), text)
    }

    pub(super) fn prompt(&self) -> Result<()> {
        self.ensure()?;
        let (body, verb) = if self.required("action") == "rm" {
            (
                json!({"action":"delete","id":self.required("value")}),
                "Deleted",
            )
        } else {
            (
                json!({
                    "action": "save",
                    "caption": self.required("value"),
                    "lyrics": self.lyrics(None, false)?,
                    "name": self.option("name"),
                    "language": self.option("language"),
                    "style": self.option("style"),
                }),
                "Saved",
            )
        };
        let result = self.post("/api/prompts", body)?;
        self.emit(
            &result,
            format!(
                "{verb} prompt {} ({})",
                string(&result["id"]),
                string(&result["name"])
            ),
        )
    }
}
