"""Which buttons need your yes, in any language.

A button that sends, deletes, pays or agrees always asks, also on Auto. Toby knows those by their English names, and by the
name the app's maker gave them inside the app (UI Automation's AutomationId, like "DeleteButton"): that one stays the same
in every language. Any other button only goes without a question when he understands it: all of its words are in WORDS,
its inner name says something harmless, or pressing it can only show another page. "Löschen" and "Exportieren" look the same to
him, so he asks about both.
"""

from __future__ import annotations

import re

# Pressing one of these can't be taken back, or gives something away.
FINAL = re.compile(r"\b(delete|remove|erase|clear|empty|discard|don'?t save|reset|format|uninstall|install|send|resend|post|publish|"
                   r"share|submit|reply|call|tweet|repost|retweet|comment|upload|go live|trash|bin|book|upgrade|buy|pay|order|checkout|purchase|subscribe|transfer|donate|confirm|accept|"
                   r"agree|allow|approve|yes|ok|overwrite|replace|merge|sign out|log ?out|shut ?down|restart|run)\b", re.I)
# shortcut: common words in programs, by hand. An English button with another word in it asks too; add the word when that's a bother.
# Leave out every word that means something else in another language, like "no" or "commander"
WORDS = frozenset("""
a about above account accounts across active activity actual add address adjust advanced after album albums alerts align alignment all alphabetical
alt an and animation animations annotate answers any app appearance application applications apps archive area arrange arrow article articles as ascending
ask assistant at attach attachment attachments audio auto automatic available avatar average back background backward balance bar basic before begin below best between
blank blocks blue bluetooth board body bold bookmark bookmarks border borders both bottom box breadcrumb brightness bring browse browser brush bullet bullets
button by calculator calendar camera cancel caption captions card cards cart cascade categories category cell cells center change changes channel channels
chapter character characters chart charts chat chats check choose circle clipboard clock close closed code collapse collection collections color colors
colour colours column columns comments common compact compare compose computer contact contacts content contents continue contrast control controls
convert copy corner count create crop ctrl current cursor custom customize cut dark dashboard data date dates day days decrease default demo
descending description design desktop detail details device devices diagram dictionary direction disk display distribute document documents done
double down download downloads draft drafts drag draw drawing drive drop due duplicate duration during each earlier edit editing editor effect effects
email emoji english entire equation error errors event events every excel exit expand explore explorer export extension extensions external extra
fast favorite favorites favourite favourites feature features feedback field fields file files fill filter filters find finish first fit flag
flip folder folders follow following font fonts footer for forward found frame free from front full fullscreen function
gallery general get getting go graph green grid group groups guide guides handwriting header headers heading headings
height help here hidden hide high highlight history home horizontal hour hours how icon icons image images import in increase indent
index info information inline input insert inside inspect instructions interface internet invert is issue issues it italic item items
join justify keep key keyboard keys label labels landscape language languages large last later latest layer layers layout learn left length less
letter letters level levels library light line lines link links list lists live load local location locations lock logo low main manage many map maps
margin margins mark markdown match maximize me media medium meeting meetings menu message messages microphone middle minimize minute minutes mode
month months more most mouse move movie movies music mute my name names navigate navigation network new newest news next night normal note notebook notes
notification notifications now number numbering numbers object objects of off office offline old oldest on one online only opacity open options or orders
orientation original other others our out outline output overview page pages paint pane panel paper paragraph part past paste path pause pdf pen pencil people
percent person phone photo photos picture pictures pin pinned play playback playlist playlists plus point pointer popular portrait position
preferences presentation preview previous print printer privacy private problem problems profile profiles program programs progress project projects
properties property question questions quick quiet quote radio random range rate read reader reading ready recent recently recommended record red redo
refresh region related release reload reminder reminders rename repeat report reports resize resolution result results resume return review
right rotate rounded row rows ruler same save saved scale schedule screen screenshot scroll search second seconds section sections see select selected
selection separator session set settings shape shapes sheet sheets shift shopping short shortcut shortcuts show shuffle side sidebar
simple single site sites size skip slide slides slideshow small snap snapshot snooze song songs sort sound sounds source space spacing speaker speech speed
spelling split spreadsheet square standard star start started state statistics status step steps stop storage story strikethrough style styles
subject subtitle subtitles summary support switch symbol symbols sync system tab table tables tabs task tasks template templates terminal test
tests text than that the theme themes then these this thumbnail thumbnails tick tile tiles time timeline timer times tip tips title titles to today
toggle tomorrow tool toolbar tools top total track tracks translate transparency tree trending turn tutorial type types unarchive unbookmark underline undo unlock
unmute unpin unread unselect unstar up update updates url use user users using value values version versions vertical video videos view viewer views visible
visual volume watch weather web website week weekly weeks welcome what whats when where which white whole why width wiki window windows with word words
workspace wrap write year years yellow yesterday you your zoom
""".split())
# An inner name with only these says nothing about what the button does, like "LeftButton" or "DialogContent"
_NOTHING = frozenset("""a an and app arrow bar basic big border bottom box btn button card cell center column content contents control controls custom default
dialog field first footer form frame full grid group header icon icons image in item items label large last layer layout left light line link list lists
main menu middle mnu new normal number object of on one or page pages pane panel part photo picture point right row second section shape side sidebar simple small space
standard state status sub symbol tab table template text the theme tile title to tool toolbar tools top type user value view web window with word words""".split())
SHOWS = {"TabItem", "TreeItem", "ComboBox"}  # pressing these goes to a page, unfolds something or opens a list


def _words(inner: str) -> str:
    """"btnSaveAs_1" → "btn Save As"."""
    return " ".join(re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", inner))


def _understood(name: str) -> bool:
    words = [w for w in re.findall(r"[^\W\d_]+", name.lower()) if len(w) > 1]  # not the B in "Bold (Ctrl+B)"
    return bool(words) and WORDS.issuperset(words)


def risk(name: str, inner: str = "", kind: str = "") -> str:
    """"write" or "sensitive". name: as shown. inner: its AutomationId. kind: one of uia.KINDS."""
    name, inner = name.replace("’", "'"), _words(inner)
    if FINAL.search(name) or FINAL.search(inner):
        return "sensitive"
    says_it = _understood(" ".join(w for w in inner.split() if w.lower() not in _NOTHING))
    return "write" if kind in SHOWS or says_it or _understood(name) else "sensitive"
