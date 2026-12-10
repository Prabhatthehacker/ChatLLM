"""Generate an editable PowerPoint deck from structured slide content."""
from pathlib import Path

def create_deck(output: Path, title: str, slides: list[dict]) -> str:
    try:
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt
    except ImportError as exc:
        raise RuntimeError("Install python-pptx to generate slide decks (pip install python-pptx)") from exc
    if not isinstance(slides, list) or not 1 <= len(slides) <= 40:
        raise ValueError("A deck must contain between 1 and 40 content slides")
    deck=Presentation(); deck.slide_width=Inches(13.333); deck.slide_height=Inches(7.5)
    cover=deck.slides.add_slide(deck.slide_layouts[6])
    bg=cover.background.fill; bg.solid(); bg.fore_color.rgb=RGBColor(16,35,64)
    box=cover.shapes.add_textbox(Inches(.9), Inches(2.3), Inches(11.4), Inches(2.0))
    tf=box.text_frame; tf.word_wrap=True; p=tf.paragraphs[0]; p.text=title[:180]; p.font.name="Aptos Display"; p.font.size=Pt(34); p.font.bold=True; p.font.color.rgb=RGBColor(255,255,255)
    sub=cover.shapes.add_textbox(Inches(.95), Inches(4.55), Inches(11.4), Inches(.6)); p=sub.text_frame.paragraphs[0]; p.text="Created with Chat LLM"; p.font.size=Pt(15); p.font.color.rgb=RGBColor(184,204,230)
    for n,item in enumerate(slides, start=1):
        if not isinstance(item,dict): raise ValueError(f"Slide {n} must be an object")
        slide=deck.slides.add_slide(deck.slide_layouts[6])
        strip=slide.shapes.add_shape(1,0,0,deck.slide_width,Inches(.14)); strip.fill.solid(); strip.fill.fore_color.rgb=RGBColor(38,112,219); strip.line.fill.background()
        head=slide.shapes.add_textbox(Inches(.7), Inches(.52), Inches(11.9), Inches(.8)); p=head.text_frame.paragraphs[0]; p.text=str(item.get("title",f"Slide {n}"))[:180]; p.font.name="Aptos Display"; p.font.size=Pt(26); p.font.bold=True; p.font.color.rgb=RGBColor(16,35,64)
        bullets=item.get("bullets",[])
        if not isinstance(bullets,list) or len(bullets)>8: raise ValueError(f"Slide {n} may contain at most 8 bullets")
        body=slide.shapes.add_textbox(Inches(.95), Inches(1.65), Inches(11.35), Inches(5.25)); tf=body.text_frame; tf.word_wrap=True
        for i,text in enumerate(bullets):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph(); p.text=str(text)[:500]; p.level=0; p.font.name="Aptos"; p.font.size=Pt(19); p.font.color.rgb=RGBColor(49,62,78); p.space_after=Pt(15)
        foot=slide.shapes.add_textbox(Inches(.7), Inches(7.06), Inches(11.9), Inches(.25)); p=foot.text_frame.paragraphs[0]; p.text=f"{title[:70]}  ·  {n}/{len(slides)}"; p.font.size=Pt(9); p.font.color.rgb=RGBColor(110,122,140)
    output.parent.mkdir(parents=True,exist_ok=True); deck.save(output)
    return f"Created editable PowerPoint deck with {len(slides)+1} slides at {output}"
