"""Public metadata probes do not download the response body."""
from unittest.mock import Mock
import public_download

def test_public_metadata_probe_falls_back_to_get_without_reading_body(monkeypatch):
    import socket
    monkeypatch.setattr(public_download,'resolve',lambda *a,**k:[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))])
    head=Mock(status=405)
    response=Mock(status=200)
    response.getheader.side_effect=lambda key,default=None: {'Content-Type':'video/mp4'}.get(key,default)
    connection=Mock();connection.getresponse.side_effect=[head,response]
    monkeypatch.setattr(public_download.http.client,'HTTPSConnection',lambda *a,**k:connection)
    assert public_download.probe('https://example.test/movie') == (200,'video/mp4','https://example.test/movie')
    assert [call.args[0] for call in connection.request.call_args_list] == ['HEAD','GET']
    response.read.assert_not_called();response.read1.assert_not_called()

