from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.models import AudienceProfile, BrandProfile, BrandVoice, ContentPillar, Membership, ResearchPreferences
from app.schemas import BrandWrite


def save_brand(db: Session, membership: Membership, payload: BrandWrite, brand: BrandProfile | None = None) -> BrandProfile:
    if brand is None:
        brand = BrandProfile(workspace_id=membership.workspace_id, name=payload.name)
        db.add(brand)
        db.flush()
        audience = AudienceProfile(brand_id=brand.id)
        voice = BrandVoice(brand_id=brand.id)
        prefs = ResearchPreferences(brand_id=brand.id)
        db.add_all([audience, voice, prefs])
    else:
        audience = brand.audience or AudienceProfile(brand_id=brand.id)
        voice = brand.voice or BrandVoice(brand_id=brand.id)
        prefs = brand.preferences or ResearchPreferences(brand_id=brand.id)
        if brand.audience is None:
            db.add(audience)
        if brand.voice is None:
            db.add(voice)
        if brand.preferences is None:
            db.add(prefs)
    brand.name = payload.name
    brand.website = payload.website
    brand.industry = payload.industry
    brand.brand_type = payload.brand_type
    brand.business_description = payload.business_description
    brand.product_description = payload.product_description
    brand.onboarding_completed = True
    audience.target_audience = "\n".join(payload.target_audience)
    audience.characteristics = payload.characteristics
    audience.problems = payload.problems
    audience.questions = payload.questions
    audience.geographic_market = payload.geographic_market
    for existing in list(brand.pillars):
        db.delete(existing)
    db.flush()
    for index, pillar in enumerate(payload.pillars):
        db.add(ContentPillar(brand_id=brand.id, name=pillar.name.strip(), description=pillar.description.strip(), position=index))
    voice.tones = list(payload.tones)
    voice.writing_style = payload.writing_style.strip()
    voice.words_to_use = [item.strip() for item in payload.words_to_use if item.strip()]
    voice.words_to_avoid = [item.strip() for item in payload.words_to_avoid if item.strip()]
    voice.example_posts = list(payload.example_posts)
    flag_modified(voice, "tones")
    flag_modified(voice, "words_to_use")
    flag_modified(voice, "words_to_avoid")
    flag_modified(voice, "example_posts")
    prefs.topics = [item.strip() for item in payload.topics if item.strip()]
    prefs.topics_to_avoid = [item.strip() for item in payload.topics_to_avoid if item.strip()]
    prefs.goals = list(payload.goals)
    prefs.platforms = list(payload.platforms)
    prefs.time_window_hours = payload.time_window_hours
    prefs.rss_feeds = list(payload.rss_feeds)
    prefs.enable_hacker_news = payload.enable_hacker_news
    prefs.timezone = payload.timezone.strip() or "UTC"
    prefs.cadence = [slot.model_dump() for slot in payload.cadence]
    flag_modified(prefs, "topics")
    flag_modified(prefs, "topics_to_avoid")
    flag_modified(prefs, "goals")
    flag_modified(prefs, "platforms")
    flag_modified(prefs, "rss_feeds")
    flag_modified(prefs, "cadence")
    if not membership.active_brand_id:
        membership.active_brand_id = brand.id
    db.commit()
    db.refresh(brand)
    return brand
