// Versioned pgagent:component declaration candidate v1.
//
// Keep this file byte-identical in DIG-SECTION and DIG-SURFACE.  The carrier
// admits canonical JSON only; digest code elsewhere always commits raw bytes.

use std::collections::HashSet;

use crate::strict_json::{parse_strict, JsonError, JsonKind, JsonValue};

pub const DECLARATION_SECTION_NAME: &str = "pgagent:component";
pub const DECLARATION_SCHEMA: &str = "v29-wasm-admission-declaration-v1";
pub const DECLARATION_SCHEMA_VERSION: i64 = 1;
pub const PARSER_COORDINATE: &str =
    "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0";
pub const MAX_COMPONENT_BYTES: usize = 65536;
pub const MAX_JSON_BYTES: usize = 4096;
pub const MAX_JSON_DEPTH: usize = 8;
pub const MAX_IMPORTS: usize = 64;
pub const MAX_EXPORTS: usize = 64;
pub const MAX_CAPABILITIES: usize = 64;
pub const MAX_STRING_BYTES: usize = 256;

const ROOT_FIELDS: [&str; 7] = [
    "schema",
    "schema_version",
    "profile",
    "component",
    "imports",
    "exports",
    "capabilities",
];
const COMPONENT_FIELDS: [&str; 3] = ["package", "version", "world"];

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ComponentIdentity {
    pub package: String,
    pub version: String,
    pub world: String,
}

impl ComponentIdentity {
    pub fn abi_coordinate(&self) -> String {
        format!("{}@{}#{}", self.package, self.version, self.world)
    }
}

#[derive(Debug, Clone)]
pub struct Declaration {
    pub schema: String,
    pub schema_version: i64,
    pub profile: String,
    pub component: ComponentIdentity,
    pub imports: Vec<String>,
    pub exports: Vec<String>,
    pub capabilities: Vec<String>,
    pub capabilities_span: (usize, usize),
}

fn as_string<'a>(value: &'a JsonValue, field: &str) -> Result<&'a str, JsonError> {
    match &value.kind {
        JsonKind::String(s) => Ok(s),
        _ => Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be a string"),
        )),
    }
}

fn as_integer(value: &JsonValue, field: &str) -> Result<i64, JsonError> {
    let JsonKind::Number(raw) = &value.kind else {
        return Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an integer"),
        ));
    };
    if raw.contains('.') || raw.contains('e') || raw.contains('E') {
        return Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an integer"),
        ));
    }
    raw.parse::<i64>().map_err(|_| {
        JsonError::new(
            "invalid_number",
            format!("field '{field}' is not a representable integer"),
        )
    })
}

fn as_object<'a>(
    value: &'a JsonValue,
    field: &str,
) -> Result<&'a Vec<(String, JsonValue)>, JsonError> {
    match &value.kind {
        JsonKind::Object(pairs) => Ok(pairs),
        _ => Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an object"),
        )),
    }
}

fn check_fields(
    pairs: &[(String, JsonValue)],
    allowed: &[&str],
    context: &str,
) -> Result<(), JsonError> {
    let keys: HashSet<&str> = pairs.iter().map(|(key, _)| key.as_str()).collect();
    for (key, _) in pairs {
        if !allowed.contains(&key.as_str()) {
            return Err(JsonError::new(
                "unknown_field",
                format!("unknown {context} field '{key}'"),
            ));
        }
    }
    for field in allowed {
        if !keys.contains(field) {
            return Err(JsonError::new(
                "missing_field",
                format!("missing {context} field '{field}'"),
            ));
        }
    }
    Ok(())
}

fn get<'a>(pairs: &'a [(String, JsonValue)], key: &str) -> &'a JsonValue {
    pairs
        .iter()
        .find(|(candidate, _)| candidate == key)
        .map(|(_, value)| value)
        .expect("presence checked above")
}

fn validate_string(value: &str, field: &str) -> Result<(), JsonError> {
    if value.is_empty() {
        return Err(JsonError::new(
            "invalid_string",
            format!("field '{field}' must not be empty"),
        ));
    }
    if value.len() > MAX_STRING_BYTES {
        return Err(JsonError::new(
            "string_size_limit",
            format!("field '{field}' exceeds {MAX_STRING_BYTES} UTF-8 bytes"),
        ));
    }
    if value.chars().any(char::is_control) {
        return Err(JsonError::new(
            "invalid_string",
            format!("field '{field}' contains a control character"),
        ));
    }
    Ok(())
}

fn as_string_array(value: &JsonValue, field: &str, limit: usize) -> Result<Vec<String>, JsonError> {
    let JsonKind::Array(items) = &value.kind else {
        return Err(JsonError::new(
            "invalid_type",
            format!("field '{field}' must be an array of strings"),
        ));
    };
    if items.len() > limit {
        return Err(JsonError::new(
            match field {
                "imports" => "import_count_limit",
                "exports" => "export_count_limit",
                "capabilities" => "capability_count_limit",
                _ => "array_count_limit",
            },
            format!("field '{field}' exceeds {limit} entries"),
        ));
    }
    let mut out = Vec::new();
    let mut seen = HashSet::new();
    for item in items {
        let s = as_string(item, field)?;
        validate_string(s, field)?;
        if !seen.insert(s.to_string()) {
            return Err(JsonError::new(
                "duplicate_entry",
                format!("field '{field}' contains duplicate entry '{s}'"),
            ));
        }
        out.push(s.to_string());
    }
    if out.windows(2).any(|pair| pair[0].as_bytes() >= pair[1].as_bytes()) {
        return Err(JsonError::new(
            "noncanonical_array_order",
            format!("field '{field}' must be sorted by raw UTF-8 bytes"),
        ));
    }
    Ok(out)
}

fn valid_wit_identifier(value: &str) -> bool {
    let mut parts = value.split('-');
    let Some(first) = parts.next() else { return false };
    if first.is_empty() || !first.as_bytes()[0].is_ascii_lowercase() {
        return false;
    }
    std::iter::once(first)
        .chain(parts)
        .all(|part| !part.is_empty() && part.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit()))
}

fn valid_version(value: &str) -> bool {
    let parts: Vec<&str> = value.split('.').collect();
    parts.len() == 3
        && parts.iter().all(|part| {
            !part.is_empty()
                && part.bytes().all(|b| b.is_ascii_digit())
                && (part.len() == 1 || !part.starts_with('0'))
                && part.parse::<u32>().is_ok()
        })
}

fn parse_identity(value: &JsonValue) -> Result<ComponentIdentity, JsonError> {
    let pairs = as_object(value, "component")?;
    check_fields(pairs, &COMPONENT_FIELDS, "component")?;
    let package = as_string(get(pairs, "package"), "component.package")?;
    let version = as_string(get(pairs, "version"), "component.version")?;
    let world = as_string(get(pairs, "world"), "component.world")?;
    for (field, value) in [("package", package), ("version", version), ("world", world)] {
        validate_string(value, field)?;
    }
    let mut package_parts = package.split(':');
    let valid_package = match (package_parts.next(), package_parts.next(), package_parts.next()) {
        (Some(namespace), Some(name), None) => {
            valid_wit_identifier(namespace) && valid_wit_identifier(name)
        }
        _ => false,
    };
    if !valid_package || !valid_version(version) || !valid_wit_identifier(world) {
        return Err(JsonError::new(
            "invalid_component_identity",
            "component requires WIT package 'namespace:name', strict x.y.z version, and WIT world identifier",
        ));
    }
    Ok(ComponentIdentity {
        package: package.to_string(),
        version: version.to_string(),
        world: world.to_string(),
    })
}

fn push_json_string(out: &mut Vec<u8>, value: &str) {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    out.push(b'"');
    for ch in value.chars() {
        match ch {
            '"' => out.extend_from_slice(b"\\\""),
            '\\' => out.extend_from_slice(b"\\\\"),
            '\u{0008}' => out.extend_from_slice(b"\\b"),
            '\u{0009}' => out.extend_from_slice(b"\\t"),
            '\u{000a}' => out.extend_from_slice(b"\\n"),
            '\u{000c}' => out.extend_from_slice(b"\\f"),
            '\u{000d}' => out.extend_from_slice(b"\\r"),
            c if c <= '\u{001f}' => {
                let n = c as u8;
                out.extend_from_slice(b"\\u00");
                out.push(HEX[(n >> 4) as usize]);
                out.push(HEX[(n & 0x0f) as usize]);
            }
            c => {
                let mut buf = [0u8; 4];
                out.extend_from_slice(c.encode_utf8(&mut buf).as_bytes());
            }
        }
    }
    out.push(b'"');
}

fn push_field_name(out: &mut Vec<u8>, name: &str, first: &mut bool) {
    if !*first {
        out.push(b',');
    }
    *first = false;
    push_json_string(out, name);
    out.push(b':');
}

fn push_array(out: &mut Vec<u8>, values: &[String]) {
    out.push(b'[');
    for (index, value) in values.iter().enumerate() {
        if index != 0 {
            out.push(b',');
        }
        push_json_string(out, value);
    }
    out.push(b']');
}

pub fn canonical_declaration_bytes(declaration: &Declaration) -> Vec<u8> {
    // Root and component keys are in raw UTF-8 lexicographic order.  Arrays
    // were already required to be sorted; this function never normalizes an
    // invalid input into an admissible one.
    let mut out = Vec::new();
    out.push(b'{');
    let mut first = true;
    push_field_name(&mut out, "capabilities", &mut first);
    push_array(&mut out, &declaration.capabilities);
    push_field_name(&mut out, "component", &mut first);
    out.push(b'{');
    let mut component_first = true;
    push_field_name(&mut out, "package", &mut component_first);
    push_json_string(&mut out, &declaration.component.package);
    push_field_name(&mut out, "version", &mut component_first);
    push_json_string(&mut out, &declaration.component.version);
    push_field_name(&mut out, "world", &mut component_first);
    push_json_string(&mut out, &declaration.component.world);
    out.push(b'}');
    push_field_name(&mut out, "exports", &mut first);
    push_array(&mut out, &declaration.exports);
    push_field_name(&mut out, "imports", &mut first);
    push_array(&mut out, &declaration.imports);
    push_field_name(&mut out, "profile", &mut first);
    push_json_string(&mut out, &declaration.profile);
    push_field_name(&mut out, "schema", &mut first);
    push_json_string(&mut out, &declaration.schema);
    push_field_name(&mut out, "schema_version", &mut first);
    out.extend_from_slice(declaration.schema_version.to_string().as_bytes());
    out.push(b'}');
    out
}

pub fn parse_declaration(
    decl_bytes: &[u8],
    supported_profile: &str,
) -> Result<Declaration, JsonError> {
    if decl_bytes.len() > MAX_JSON_BYTES {
        return Err(JsonError::new(
            "declaration_size_limit",
            format!("declaration exceeds {MAX_JSON_BYTES} bytes"),
        ));
    }
    let root = parse_strict(decl_bytes, MAX_JSON_DEPTH)?;
    let pairs = as_object(&root, "declaration")?;
    check_fields(pairs, &ROOT_FIELDS, "declaration")?;
    let schema = as_string(get(pairs, "schema"), "schema")?;
    validate_string(schema, "schema")?;
    if schema != DECLARATION_SCHEMA {
        return Err(JsonError::new("schema_mismatch", "unsupported declaration schema"));
    }
    let schema_version = as_integer(get(pairs, "schema_version"), "schema_version")?;
    if schema_version != DECLARATION_SCHEMA_VERSION {
        return Err(JsonError::new(
            "schema_version_unsupported",
            format!("declaration schema_version {schema_version} is not 1"),
        ));
    }
    let profile = as_string(get(pairs, "profile"), "profile")?;
    validate_string(profile, "profile")?;
    if profile != supported_profile {
        return Err(JsonError::new(
            "unsupported_profile",
            format!("declaration profile '{profile}' is not '{supported_profile}'"),
        ));
    }
    let component = parse_identity(get(pairs, "component"))?;
    let imports = as_string_array(get(pairs, "imports"), "imports", MAX_IMPORTS)?;
    let exports = as_string_array(get(pairs, "exports"), "exports", MAX_EXPORTS)?;
    let capabilities_value = get(pairs, "capabilities");
    let capabilities = as_string_array(capabilities_value, "capabilities", MAX_CAPABILITIES)?;
    let declaration = Declaration {
        schema: schema.to_string(),
        schema_version,
        profile: profile.to_string(),
        component,
        imports,
        exports,
        capabilities,
        capabilities_span: capabilities_value.span,
    };
    if canonical_declaration_bytes(&declaration) != decl_bytes {
        return Err(JsonError::new(
            "noncanonical_encoding",
            "declaration bytes differ from canonical declaration encoding",
        ));
    }
    Ok(declaration)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn base() -> Declaration {
        Declaration {
            schema: DECLARATION_SCHEMA.to_string(),
            schema_version: 1,
            profile: "v29-wasm-admission-profile-v1".to_string(),
            component: ComponentIdentity {
                package: "pgagent:fiber-core".to_string(),
                version: "1.0.0".to_string(),
                world: "fiber".to_string(),
            },
            imports: vec![],
            exports: vec!["step".to_string()],
            capabilities: vec![],
            capabilities_span: (0, 0),
        }
    }

    #[test]
    fn canonical_roundtrip_and_whitespace_rejection() {
        let declaration = base();
        let bytes = canonical_declaration_bytes(&declaration);
        assert_eq!(parse_declaration(&bytes, &declaration.profile).unwrap().component, declaration.component);
        let spaced = String::from_utf8(bytes).unwrap().replace("\"capabilities\":[]", "\"capabilities\":[ ]");
        assert_eq!(parse_declaration(spaced.as_bytes(), &declaration.profile).unwrap_err().code, "noncanonical_encoding");
    }
}
