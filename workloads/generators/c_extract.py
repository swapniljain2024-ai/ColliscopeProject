"""Turn C source into a symbol-table trace with a real C parser (pycparser).

What is extracted
  DECLARE      variables, parameters of function definitions, functions,
               typedef names, enumeration constants
  LOOKUP       every identifier used in an expression (pycparser ``ID`` nodes)
  ENTER/EXIT   function bodies, nested blocks, and C99 ``for`` statements

What is not extracted (see SUPPORTED / UNSUPPORTED below)
"""
from __future__ import annotations

import os
import re

from pycparser import c_ast, c_parser

SUPPORTED = [
    "Variable, array and pointer declarations, with initialisers",
    "Function definitions and their parameters; function prototypes (name only)",
    "typedef names and enumeration constants (as declarations)",
    "Nested blocks, if/else, while, do-while, for (C99 for-scope), switch, return",
    "Identifier uses in expressions, calls, array subscripts and assignments",
]
UNSUPPORTED = [
    "Preprocessor directives in pasted code (#include, #define ...) are removed, with a warning; macros are not expanded",
    "Struct/union tags and member names are not entered in the table (C keeps them in separate name spaces)",
    "A use of a typedef name as a type is not counted as a lookup",
    "Parameter names in prototypes without a body are not declared",
    "Labels and goto targets are ignored",
    "GNU or MSVC extensions (__attribute__, __asm__, __declspec ...) are parse errors unless preprocessed away",
    "Code that uses a type name pycparser has not seen a typedef for is a parse error",
]


class ExtractError(ValueError):
    pass


def strip_comments(text):
    """Remove comments, keeping newlines so line numbers stay correct."""
    def repl(m):
        s = m.group(0)
        if s.startswith("/"):
            return "".join(ch if ch == "\n" else " " for ch in s)
        return s
    pattern = r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    return re.sub(pattern, repl, text, flags=re.S)


def strip_directives(text):
    """Blank out preprocessor lines. Returns (text, warnings)."""
    out, warnings = [], []
    cont = False
    for no, line in enumerate(text.split("\n"), 1):
        if cont or line.lstrip().startswith("#"):
            if not cont:
                warnings.append("line %d: preprocessor directive ignored: %s" % (no, line.strip()[:60]))
            cont = line.rstrip().endswith("\\")
            out.append("")
        else:
            out.append(line)
    return "\n".join(out), warnings


def type_string(node):
    if isinstance(node, c_ast.TypeDecl):
        return type_string(node.type)
    if isinstance(node, c_ast.IdentifierType):
        return "_".join(node.names)
    if isinstance(node, c_ast.PtrDecl):
        return type_string(node.type) + "*"
    if isinstance(node, c_ast.ArrayDecl):
        return type_string(node.type) + "[]"
    if isinstance(node, c_ast.FuncDecl):
        return "function"
    if isinstance(node, c_ast.Struct):
        return "struct_%s" % (node.name or "anon")
    if isinstance(node, c_ast.Union):
        return "union_%s" % (node.name or "anon")
    if isinstance(node, c_ast.Enum):
        return "enum_%s" % (node.name or "anon")
    return "unknown"


class _Walker:
    def __init__(self, only_files=None):
        self.ops = []
        self.only = only_files
        self.info = {"functions": 0, "variables": 0, "parameters": 0, "typedefs": 0,
                     "enum_constants": 0, "prototypes": 0, "struct_members_skipped": 0,
                     "labels_skipped": 0, "top_level_skipped_other_files": 0}

    def line(self, node):
        return node.coord.line if node is not None and node.coord else 0

    def emit(self, kind, name="", typ="", line=0):
        self.ops.append({"kind": kind, "name": name, "type": typ, "line": line})

    def top(self, ast):
        for ext in ast.ext:
            if self.only is not None:
                f = os.path.basename(ext.coord.file) if ext.coord and ext.coord.file else ""
                if f not in self.only:
                    self.info["top_level_skipped_other_files"] += 1
                    continue
            self.visit(ext)

    def visit(self, node, func_body=False):
        if node is None:
            return
        m = getattr(self, "v_" + type(node).__name__, None)
        if m is not None:
            if isinstance(node, c_ast.Compound):
                m(node, func_body)
            else:
                m(node)
            return
        for _, child in node.children():
            self.visit(child)

    # ---- declarations
    def v_Typedef(self, node):
        self.emit("DECLARE", node.name, "typedef", self.line(node))
        self.info["typedefs"] += 1
        self.type_parts(node.type)

    def type_parts(self, t):
        """Enumerators and array-size expressions inside a type."""
        while t is not None:
            if isinstance(t, c_ast.Enum):
                self.v_Enum(t)
                return
            if isinstance(t, (c_ast.Struct, c_ast.Union)):
                self.v_Struct(t)
                return
            if isinstance(t, c_ast.ArrayDecl):
                self.visit(t.dim)
            if isinstance(t, c_ast.FuncDecl):
                return
            t = getattr(t, "type", None)

    def v_Decl(self, node, param=False):
        if isinstance(node.type, c_ast.FuncDecl):
            if node.name:
                self.emit("DECLARE", node.name, "function", self.line(node))
                self.info["prototypes"] += 1
            return
        if node.name:
            self.emit("DECLARE", node.name, type_string(node.type), self.line(node))
            self.info["parameters" if param else "variables"] += 1
        self.type_parts(node.type)
        self.visit(node.init)

    def v_DeclList(self, node):
        for d in node.decls:
            self.visit(d)

    def v_Enum(self, node):
        if node.values:
            for e in node.values.enumerators:
                self.emit("DECLARE", e.name, "enum_constant", self.line(e))
                self.info["enum_constants"] += 1
                self.visit(e.value)

    def v_Struct(self, node):
        self.info["struct_members_skipped"] += len(node.decls or [])

    v_Union = v_Struct

    def v_FuncDef(self, node):
        self.emit("DECLARE", node.decl.name, "function", self.line(node.decl))
        self.info["functions"] += 1
        self.emit("ENTER_SCOPE")
        args = node.decl.type.args
        if args:
            for p in args.params:
                if isinstance(p, c_ast.Decl):
                    self.v_Decl(p, param=True)
        self.visit(node.body, func_body=True)
        self.emit("EXIT_SCOPE")

    # ---- statements
    def v_Compound(self, node, func_body=False):
        if not func_body:
            self.emit("ENTER_SCOPE")
        for item in node.block_items or []:
            self.visit(item)
        if not func_body:
            self.emit("EXIT_SCOPE")

    def v_For(self, node):
        self.emit("ENTER_SCOPE")
        for part in (node.init, node.cond, node.next, node.stmt):
            self.visit(part)
        self.emit("EXIT_SCOPE")

    def v_Label(self, node):
        self.info["labels_skipped"] += 1
        self.visit(node.stmt)

    def v_Goto(self, node):
        self.info["labels_skipped"] += 1

    # ---- expressions
    def v_ID(self, node):
        self.emit("LOOKUP", node.name, "", self.line(node))

    def v_StructRef(self, node):
        self.visit(node.name)   # the member name is not an ordinary identifier

    def v_NamedInitializer(self, node):
        self.visit(node.expr)   # designators are member names

    def v_Typename(self, node):
        self.type_parts(node.type)


def extract_from_ast(ast, only_files=None):
    w = _Walker(only_files)
    w.top(ast)
    return w.ops, w.info


def extract_from_text(source):
    """Parse pasted C code (no preprocessor). Returns (ops, info, warnings).
    Raises ExtractError with the parser's message when the code cannot be parsed."""
    text, warnings = strip_directives(strip_comments(source))
    try:
        ast = c_parser.CParser().parse(text, filename="<input>")
    except Exception as exc:  # pycparser raises its own ParseError / AssertionError
        raise ExtractError("pycparser could not parse the code: %s" % exc)
    ops, info = extract_from_ast(ast)
    if info["struct_members_skipped"]:
        warnings.append("%d struct/union member declaration(s) were not entered in the table"
                        % info["struct_members_skipped"])
    if info["labels_skipped"]:
        warnings.append("%d label/goto statement(s) were ignored" % info["labels_skipped"])
    if info["prototypes"]:
        warnings.append("parameter names of %d prototype(s) without a body were not declared"
                        % info["prototypes"])
    return ops, info, warnings
