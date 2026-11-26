"""Precompute syntax spans for the offline source inspector."""
from pathlib import PurePosixPath

def utf16_size(text):
    # DOM String offsets count UTF-16 units, including astral characters.
    return len(text) + sum(ord(char)>0xFFFF for char in text)

def make_highlighter():
    from pygments.lexers import get_lexer_by_name, get_lexer_for_filename
    from pygments.token import Comment, Generic, Keyword, Name, Number, Operator, String
    from pygments.util import ClassNotFound

    styles = (
        (Comment.Preproc,"kw"), (Comment,"comment"),
        (Keyword.Type,"type"), (Keyword,"kw"),
        (String.Escape,"escape"), (String.Interpol,"escape"), (String,"str"),
        (Number,"num"), (Name.Function,"func"), (Name.Class,"type"),
        (Name.Builtin,"type"), (Name.Tag,"tag"), (Name.Attribute,"attr"),
        (Name.Decorator,"attr"), (Name.Variable,"attr"),
        (Name.Namespace,"type"), (Operator,"op"), (Generic.Heading,"kw"),
        (Generic.Subheading,"kw"),
    )
    aliases = {".jsonl":"json", ".mts":"typescript", ".cts":"typescript", ".mjs":"javascript", ".cjs":"javascript"}
    def highlight(path,text):
        filename = PurePosixPath(path).name
        suffix = PurePosixPath(path).suffix.lower()
        try:
            if suffix in {".html",".htm"} and ("{%" in text or "{{" in text):
                lexer = get_lexer_by_name("html+django")
            elif suffix in aliases:
                lexer = get_lexer_by_name(aliases[suffix])
            else:
                lexer = get_lexer_for_filename(filename)
        except ClassNotFound:
            return {}
        spans = {}
        line, column = 1, 0
        for _, kind, value in lexer.get_tokens_unprocessed(text):
            style = next((cls for token,cls in styles if kind in token),None)
            for index, part in enumerate(value.split("\n")):
                if index:
                    line += 1
                    column = 0
                size = utf16_size(part)
                if style and size and part.strip():
                    row = spans.setdefault(line,[])
                    if row and row[-1][0]+row[-1][1]==column and row[-1][2]==style:
                        row[-1][1] += size
                    else:
                        row.append([column,size,style])
                column += size
        return {"language":lexer.name,"syntax":spans}
    return highlight
