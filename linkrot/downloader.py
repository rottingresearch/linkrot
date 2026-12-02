# importing modules
from .colorprint import colorprint, OKGREEN, FAIL
from .threadpool import ThreadPool
from .terminal import escape_controls
from collections import defaultdict
import os
import re
import tempfile
from contextlib import closing


from urllib.request import Request, urlopen, HTTPError
from urllib.error import URLError

unicode = str

# global variable
MAX_THREADS_DEFAULT = 7
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
DOWNLOAD_CHUNK_BYTES = 64 * 1024

def sanitize_url(url):
    """ Make sure this url works with urllib2 (ascii, http, etc) """
    if not url:
        return ""
    if not re.match('^http', url, re.IGNORECASE):
        # if url and not url.startswith("http"):
        url = "https://%s" % url
    url = url.encode("ascii", "ignore").decode("utf-8")
    return url


def copy_download(response, output):
    """Copy a response in bounded chunks, rejecting oversized downloads."""
    total = 0
    while True:
        chunk = response.read(
            min(DOWNLOAD_CHUNK_BYTES, MAX_DOWNLOAD_BYTES - total + 1)
        )
        if not chunk:
            remaining = getattr(response, "length", None)
            if isinstance(remaining, int) and remaining > 0:
                raise ValueError(
                    "Incomplete download: {} bytes missing".format(remaining)
                )
            break
        total += len(chunk)
        if total > MAX_DOWNLOAD_BYTES:
            raise ValueError(
                "Download exceeds {} bytes".format(MAX_DOWNLOAD_BYTES)
            )
        output.write(chunk)


def get_status_code(url):
    """ Perform HEAD request and return status code """
    try:
        request = Request(sanitize_url(url))
        request.add_header(
            "User-Agent",
            "Mozilla/5.0 (compatible; MSIE 9.0; " "Windows NT 6.1;\
             Trident/5.0)",
        )
        request.get_method = lambda: "HEAD"
        response = urlopen(request,timeout=10)
        # print response.info()
        return response.getcode()
    except HTTPError as e:
        return e.code
    except URLError as e:
        return e.reason
    except Exception as e:
        print(escape_controls(e), escape_controls(url))
        return None


def check_refs(refs, verbose=True, max_threads=MAX_THREADS_DEFAULT):
    """ Check if urls exist """
    codes = defaultdict(list)

    def check_url(ref):
        url = ref.ref
        status_code = str(get_status_code(url))
        codes[status_code].append(ref)
        if verbose:
            if status_code == "200":
                colorprint(OKGREEN, "{} - {}".format(
                    escape_controls(status_code), escape_controls(url)))
            else:
                colorprint(FAIL, "{} - {}".format(
                    escape_controls(status_code), escape_controls(url)))

    # Start a threadpool and add the check-url tasks
    try:
        pool = ThreadPool(5)
        pool.map(check_url, refs)
        pool.wait_completion()

    except Exception as e:
        print(escape_controls(e))
    except KeyboardInterrupt:
        pass

    # Print summary
    output = "\nSummary of link checker:"
    print(output)
    if "200" in codes:
        output += "\n" + colorprint(OKGREEN, "%s working" % len(codes["200"]))
    for c in sorted(codes):
        if c != "200":
            output += "\n" + colorprint(FAIL, "{} broken (reason: {})".format(
                len(codes[c]), escape_controls(c)))
            for ref in codes[c]:
                o = "  - %s" % ref.ref
                if ref.page > 0:
                    o += " (page %s)" % ref.page
                print(escape_controls(o))
                output += "\n" + o

    return output


def download_urls(
    urls, output_directory, verbose=True, max_threads=MAX_THREADS_DEFAULT
):
    """ Download urls to a target directory """
    assert type(urls) in [list, tuple, set], "Urls must be some kind of list"
    assert len(urls), "Need urls"
    assert output_directory, "Need an output_directory"

    # Remove duplicates
    urls = list(set(urls))

    def vprint(s):
        if verbose:
            print(escape_controls(s))
# Download URL content in Directory

    def download_url(url):
        temp_path = None
        try:
            fn = url.split("/")[-1].split("?")[0]
            fn_download = os.path.join(output_directory, fn)
            request = Request(sanitize_url(url))
            request.add_header(
                "User-Agent",
                "Mozilla/5.0 (compatible; "
                "MSIE 9.0; Windows NT 6.1; Trident/5.0)",
            )
            with closing(urlopen(request, timeout=10)) as response:
                status_code = response.getcode()
                if status_code == 200:
                    with tempfile.NamedTemporaryFile(
                        dir=output_directory, delete=False
                    ) as f:
                        temp_path = f.name
                        copy_download(response, f)
                    os.replace(temp_path, fn_download)
                    temp_path = None
                    colorprint(
                        OKGREEN, "Downloaded '%s' to '%s'" %
                        (escape_controls(url), escape_controls(fn_download)))
                else:
                    colorprint(
                        FAIL, "Error downloading '%s' (%s)" %
                        (escape_controls(url), escape_controls(status_code)))
        except HTTPError as e:
            colorprint(FAIL, "Error downloading '{}' ({})".format(
                escape_controls(url), escape_controls(e.code)))
        except URLError as e:
            error_message = "Error downloading '{}' ({})".format(
                escape_controls(url), escape_controls(e.reason))
            colorprint(FAIL, error_message)
        except Exception as e:
            colorprint(FAIL, "Error downloading '{}' ({})".format(
                escape_controls(url), escape_controls(e)))
        finally:
            if temp_path is not None:
                os.unlink(temp_path)

    # Create directory
    if not os.path.exists(output_directory):
        os.makedirs(output_directory)
        vprint("Created directory '%s'" % output_directory)
# Start a threadpool and add the download url tasks.
    try:
        pool = ThreadPool(5)
        pool.map(download_url, urls)
        pool.wait_completion()

    except Exception as e:
        print(escape_controls(e))
    except KeyboardInterrupt:
        pass
