import unittest
from datetime import datetime
from html.parser import HTMLParser

from app import GalleryImage, News, app, db


class ImageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == 'img':
            self.images.append(dict(attrs))


class PublicImageFallbackTests(unittest.TestCase):
    def setUp(self):
        app.config.update(
            TESTING=True,
            SQLALCHEMY_DATABASE_URI='sqlite:///:memory:',
            SECRET_KEY='test-secret',
        )
        self.client = app.test_client()

        with app.app_context():
            db.drop_all()
            db.create_all()
            db.session.add_all([
                News(
                    title='School update',
                    content='A school update.',
                    category='general',
                    image_url='https://example.test/not-an-image',
                    is_published=True,
                    published_at=datetime.now(),
                ),
                GalleryImage(
                    filename='missing-upload.jpg',
                    album='General',
                    is_featured=True,
                ),
            ])
            db.session.commit()

    def test_public_news_and_gallery_images_have_local_fallbacks(self):
        fallback = '/static/images/gallery/building-exterior-1.jpg'

        for path in ('/', '/news', '/news/1', '/gallery'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                parser = ImageParser()
                parser.feed(response.get_data(as_text=True))
                expected_src = (
                    'https://example.test/not-an-image'
                    if path != '/gallery'
                    else '/static/images/gallery/missing-upload.jpg'
                )
                image = next(
                    (image for image in parser.images if image.get('src') == expected_src),
                    None,
                )
                self.assertIsNotNone(image)
                self.assertIn(fallback, image.get('onerror', ''))
