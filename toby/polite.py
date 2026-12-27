"""The friendly words around a request: "hey toby, can u open chrome pls" is "open chrome".

They never change what you ask, so everything that works without the AI gets the request without them. The words of a
message to someone are yours, so for those only front() is used: it leaves the end alone.
"""

from __future__ import annotations

import re

_TOBY = re.compile(r"^\s*(?:(?:hey|ok) )?toby\b[,:! ]*", re.I)
_FRONT = re.compile(r"^\s*(?:(?:please|pl[sz]+|kindly|(?:can|could|will|would) (?:you|u)|bro|bhai|yaar|dude|hey(?! (?:there|again)\b))[, ]+)+(?=\S)", re.I)
# After these the last word is what it's about: "sam is my bro", "message bhai", "the magic word is please", "play mere yaar"
_ABOUT = ("my,your,our,his,her,the,a,an,to,with,for,from,by,of,about,on,in,at,like,likes,love,loves,as,and,or,is,are,was,say,says,said,saying,word"
          ",called,named,message,msg,text,tell,call,ask,mail,email,whatsapp,ping,open,close,call me,call him,call her,call them,call it"
          ",called me,called him,called her,mere,meri,mera,tere,teri,tera,oh,jaane,kaho").split(",")
NOT_ABOUT = r"(?<=\S)" + "".join(rf"(?<!\b{w})" for w in _ABOUT)
# "toby" without a comma only after these: "fix toby" and "open project toby" are about him
_TO_HIM = "|".join(rf"(?<=\b{w})" for w in "stop,cancel,pause,wait,continue,resume,thanks,please,pls,bro,now,ok,okay,yes,no".split(","))
_END = re.compile(rf"{NOT_ABOUT}(?:,? (?:please|pl[sz]+|bro|bhai|yaar|dude|(?<!\bna )na)|, ?toby|(?:{_TO_HIM}) toby)+$", re.I)


def front(text: str) -> str:
    """Without "hey toby" and "can you please" in front."""
    return _FRONT.sub("", _TOBY.sub("", text, count=1)).strip()


def bare(text: str) -> str:
    """Also without "pls", "bro" and the signs at the end. As you wrote it: capitals stay."""
    text = _TOBY.sub("", text, count=1).strip().rstrip(" .!?")  # first: "hey toby" is only his name
    return front(_END.sub("", text)).rstrip(" .!?,")
