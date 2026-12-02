#!/usr/bin/env python
"""Check DOI retraction status using structured Crossref metadata."""

import requests
import time
from typing import Set, Dict, Optional
from urllib.parse import quote

from linkrot.colorprint import colorprint, OKBLUE, FAIL, WARNING
from linkrot.terminal import escape_controls


class RetractionChecker:
    """
    Check whether Crossref metadata explicitly links a DOI to a retraction.
    """
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Initialize the retraction checker.

        Args:
            api_key: Deprecated compatibility argument; it is not used.
        """
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'linkrot-retraction-checker/1.0'
        })

        # Cache to avoid repeated API calls for same DOIs
        self.cache = {}

        # Rate limiting
        self.last_request_time = 0
        self.min_request_interval = 1.0  # seconds between requests
    
    def _rate_limit(self):
        """Implement basic rate limiting to be respectful to the API."""
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        if time_since_last < self.min_request_interval:
            time.sleep(self.min_request_interval - time_since_last)
        self.last_request_time = time.time()
    
    def check_doi(self, doi: str) -> Dict:
        """
        Check a DOI for a structured Crossref retraction relation.

        Args:
            doi: The DOI to check (e.g., "10.1000/182")

        Returns:
            Dict containing retraction information:
            {
                'doi': str,
                'is_retracted': bool,
                'retraction_date': Optional[str],
                'reason': Optional[str],
                'notice_url': Optional[str],
                'title': Optional[str],
                'journal': Optional[str],
                'error': Optional[str]
            }
        """
        if not doi:
            return {'doi': doi, 'is_retracted': False, 'error': 'Empty DOI'}

        # Check cache first
        if doi in self.cache:
            return self.cache[doi]

        # Implement rate limiting
        self._rate_limit()
        
        result = {
            'doi': doi,
            'is_retracted': False,
            'retraction_date': None,
            'reason': None,
            'notice_url': None,
            'title': None,
            'journal': None,
            'error': None
        }
        
        try:
            crossref_info = self._check_via_crossref(doi)
            if crossref_info:
                result.update(crossref_info)

        except Exception as e:
            result['error'] = f"CrossRef: {str(e)}"
        else:
            self.cache[doi] = result

        return result
    
    def _check_via_crossref(self, doi: str) -> Optional[Dict]:
        """
        Check for an explicit retraction relation in Crossref metadata.
        """
        url = f"https://api.crossref.org/works/{quote(doi, safe='')}"
        response = self.session.get(url, timeout=10)
        if response.status_code != 200:
            raise ValueError(f"HTTP status {response.status_code}")

        data = response.json()
        work = data['message']
        if not isinstance(work, dict):
            raise ValueError("Invalid CrossRef message")

        retraction = None
        for relation in work.get('update-to', []):
            if not isinstance(relation, dict):
                continue
            relation_type = relation.get('type')
            if not isinstance(relation_type, str):
                continue
            if relation_type.lower() == 'retraction':
                retraction = relation
                break

        if retraction:
            title = work.get('title', [''])
            return {
                'is_retracted': True,
                'title': title[0] if title else None,
                'journal': (work.get('container-title', [''])[0]
                            if work.get('container-title') else None),
                'reason': 'Crossref metadata links this DOI to a retraction',
                'notice_url': (
                    'https://doi.org/{}'.format(
                        quote(retraction['DOI'], safe='')
                    )
                    if retraction.get('DOI') else
                    f"https://doi.org/{quote(doi, safe='')}"
                )
            }

        return None
    
    def check_multiple_dois(self, dois: Set[str]) -> Dict[str, Dict]:
        """
        Check multiple DOIs for retractions.

        Args:
            dois: Set of DOI strings to check

        Returns:
            Dict mapping DOI to retraction information
        """
        results = {}

        for i, doi in enumerate(dois):
            if i > 0:  # Add delay between requests
                time.sleep(0.5)

            results[doi] = self.check_doi(doi)

        return results
    
    def get_retraction_summary(self, results: Dict[str, Dict]) -> Dict:
        """
        Generate a summary of retraction check results.

        Args:
            results: Results from check_multiple_dois

        Returns:
            Summary dictionary with counts and lists
        """
        total_dois = len(results)
        retracted_dois = [doi for doi, info in results.items()
                          if info.get('is_retracted', False)]
        error_dois = [doi for doi, info in results.items()
                      if info.get('error')]

        return {
            'total_checked': total_dois,
            'retracted_count': len(retracted_dois),
            'error_count': len(error_dois),
            'retracted_dois': retracted_dois,
            'error_dois': error_dois,
            'clean_count': sum(1 for info in results.values()
                               if not info.get('is_retracted', False)
                               and not info.get('error'))
        }


def check_dois_for_retractions(dois: Set[str], verbose: bool = False) -> Dict:
    """
    Convenience function to check a set of DOIs for retractions.

    Args:
        dois: Set of DOI strings to check
        verbose: Whether to print detailed information

    Returns:
        Dictionary containing check results and summary
    """
    if not dois:
        return {
            'results': {},
            'summary': {
                'total_checked': 0, 'retracted_count': 0, 'error_count': 0,
                'retracted_dois': [], 'error_dois': [], 'clean_count': 0
            }
        }

    checker = RetractionChecker()

    if verbose:
        colorprint(OKBLUE, f"Checking {len(dois)} DOIs for retractions...")

    results = checker.check_multiple_dois(dois)
    summary = checker.get_retraction_summary(results)

    # Print results if verbose
    if verbose:
        _print_retraction_results(results, summary)

    return {
        'results': results,
        'summary': summary
    }


def _print_retraction_results(results: Dict[str, Dict], summary: Dict):
    """Print formatted retraction check results."""

    print("\nRetraction Check Results:")
    print("========================")
    print(f"Total DOIs checked: {summary['total_checked']}")
    print(f"Clean papers: {summary['clean_count']}")
    print(f"Retracted papers: {summary['retracted_count']}")
    print(f"Errors: {summary['error_count']}")

    # Print retracted papers with details
    if summary['retracted_count'] > 0:
        colorprint(FAIL, "\n⚠️  RETRACTED PAPERS FOUND:")
        for doi in summary['retracted_dois']:
            info = results[doi]
            colorprint(FAIL, f"  DOI: {escape_controls(doi)}")
            if info.get('title'):
                print(f"    Title: {escape_controls(info['title'])}")
            if info.get('journal'):
                print(f"    Journal: {escape_controls(info['journal'])}")
            if info.get('reason'):
                print(f"    Reason: {escape_controls(info['reason'])}")
            if info.get('retraction_date'):
                print("    Retraction Date: "
                      f"{escape_controls(info['retraction_date'])}")
            if info.get('notice_url'):
                print(f"    Notice: {escape_controls(info['notice_url'])}")
            print()

    # Print errors if any
    if summary['error_count'] > 0:
        colorprint(WARNING, "\n⚠️  Errors encountered:")
        for doi in summary['error_dois']:
            error = results[doi].get('error', 'Unknown error')
            print(f"  {escape_controls(doi)}: {escape_controls(error)}")


if __name__ == "__main__":
    # Test the retraction checker
    test_dois = {
        "10.1126/science.1078616",  # This might be retracted (test case)
        "10.1038/nature12373",     # Regular paper
        "10.1000/182"              # Test DOI
    }
    
    print("Testing Retraction Checker:")
    print("=" * 30)
    
    result = check_dois_for_retractions(test_dois, verbose=True)
    print(f"\nSummary: {result['summary']}")
