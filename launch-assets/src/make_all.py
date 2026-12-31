"""Regenerate every static asset. Run: python launch-assets/src/make_all.py
(Videos are built separately; see launch-assets/README.md.)"""
import render, architecture, infographic, carousel, thumb, videoframe, scenes

render.save("architecture", architecture.build(), png=True, pdf=True, scale=2)
render.save("linkedin-infographic", infographic.build(), png=True, pdf=True, scale=2)
for i in range(len(carousel.PAGES)):
    render.save(f"carousel-{i+1}", carousel.build(i), png=True, pdf=True, scale=2)
render.save("youtube-thumbnail", thumb.thumbnail(), png=True, scale=2)
render.save("github-social-preview", thumb.social(), png=True, scale=2)
for s in scenes.PROMO:
    render.save(f"video-promo-{s['id']}", videoframe.slide(s, "promo"), png=True, scale=1)
for s in scenes.FULL:
    render.save(f"video-{s['id']}", videoframe.slide(s, "full"), png=True, scale=1)
print("all static assets rendered")
