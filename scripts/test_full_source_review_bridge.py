import copy
import tempfile
import unittest
from pathlib import Path

from source_review_bridge import review

WIKI='https://wiki.biligame.com/gwdz/Test'
GAMEWITH='https://xn--eckwa2aa3a9c8j8bve9d.gamewith.jp/article/show/123'
LAB='https://game.technophere.com/monst/char/10/'
ACQ={'入手方法':['ガチャ（限定）']}


def record(n,formation='獣神化',label=None,**kw):
    return {'dexNo':n,'name':label or f'検証{n}','element':'火','formation':formation,
            'race':'亜人','shot':'反射','battleType':'バランス','rarity':6,
            'pageMetadata':copy.deepcopy(ACQ),**kw}


def existing(n,formation='獣神化',**kw):
    return record(n,formation,source_url=LAB+f'#f{n}',**kw)


def candidate(n,formation='獣神化',**kw):
    return record(n,formation,source_url=WIKI,sourceEvidence={'bwiki':WIKI,'gamewith':GAMEWITH},
                  image_source='https://patchwiki.biligame.com/images/gwdz/a/test.png',
                  publishable=False,status='staged',issues=[],**kw)


def relationship(a,b,**kw):
    r={'from':a,'to':b,'kind':'evolution','reviewed':True,'evidence':[{'source':'bwiki','url':WIKI,'from':a,'to':b}]}
    r.update(kw)
    return r


def report(rows, links=None, previous=None, manifest=None, **kw):
    previous=previous if previous is not None else [existing(10)]
    manifest=manifest or {'activeDexNos':[10],'historicalDexNos':[],'retiredTo':{},'contentRevision':'synthetic'}
    return review(manifest,previous,{'mode':'offline_source_review','publishable':False,'characters':rows},links or [],**kw)


class DualSourceReviewTests(unittest.TestCase):
    def test_same_page_not_relationship(self):
        r=report([candidate(11,'獣神化前'),candidate(12),candidate(13)])
        self.assertEqual([x['recognitionTargets'] for x in r['candidateReview']],[[],[],[]])
        self.assertEqual(r['automaticRetirements'],[])
        self.assertFalse(r['autoRegister'])

    def test_explicit_branch_and_single_relation(self):
        r=report([candidate(11,'獣神化前'),candidate(12),candidate(13)],
                 [relationship(11,12),relationship(11,13)])
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[12,13])
        self.assertEqual(r['candidateReview'][0]['mappingDecision'],'choose_target_review')

    def test_only_exact_higher_path(self):
        r=report([candidate(11,'進化前'),candidate(12,'進化'),candidate(13)],
                 [relationship(11,12),relationship(12,13)])
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[13])
        self.assertEqual(r['candidateReview'][0]['mappingDecision'],'single_target_review')

    def test_unreviewed_relationship_never_used(self):
        r=report([candidate(11,'獣神化前'),candidate(12)],[relationship(11,12,reviewed=False)])
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[])
        self.assertEqual(r['relationshipIssues'][0]['reason'],'relationship not explicitly reviewed')

    def test_ambiguity_or_different_element_rejected(self):
        r=report([candidate(11,'獣神化前'),candidate(12,element='水'),candidate(13,'獣神化前')],
                 [relationship(11,12),relationship(11,13)])
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[])
        self.assertEqual(len(r['relationshipIssues']),2)

    def test_identity_conflict_preserves_existing(self):
        r=report([candidate(10,label='別名'),candidate(12,'真獣神化')],[relationship(10,12)])
        self.assertEqual(r['candidateReview'][0]['status'],'published_identity_conflict')
        self.assertEqual(r['preservedActiveDexNos'],[10])
        self.assertEqual(r['candidateReview'][0]['existingSourceUrl'],LAB+'#f10')
        self.assertEqual(r['automaticRetirements'],[])
        self.assertEqual(r['relationshipIssues'][0]['reason'],'conflicting staged endpoint')

    def test_same_dex_keeps_legacy_provenance(self):
        r=report([candidate(10)])
        self.assertEqual(r['candidateReview'][0]['status'],'existing_active_preserved')
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[10])
        self.assertEqual(r['candidateReview'][0]['existingSourceUrl'],LAB+'#f10')

    def test_historical_ids_preserve_approved_targets(self):
        r=report([candidate(10)],previous=[existing(10),existing(20,'真獣神化')],
                 manifest={'activeDexNos':[20],'historicalDexNos':[10],'retiredTo':{'10':20}})
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[20])
        self.assertEqual(r['candidateReview'][0]['mappingDecision'],'approved_successor_preserved')
        self.assertEqual(r['preservedHistoricalDexNos'],[10])

    def test_candidate_cannot_publish_or_rewrite_legacy(self):
        c=candidate(10)
        c['publishable']=True
        r=report([c])
        self.assertEqual(r['candidateReview'],[])
        self.assertEqual(r['preservedActiveDexNos'],[10])
        self.assertFalse(r['publishable'])

    def test_corrupt_published_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            report([],manifest={'activeDexNos':[10,20],'historicalDexNos':[]})
        with self.assertRaises(ValueError):
            report([],previous=[existing(10),existing(20)],
                   manifest={'activeDexNos':[20],'historicalDexNos':[10],'retiredTo':{'10':30}})

    def test_unknown_acquisition_no_guess(self):
        r=report([candidate(11,'獣神化前',pageMetadata={}),candidate(12)],[relationship(11,12)])
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[])
        self.assertIn('acquisition',r['relationshipIssues'][0]['reason'])

    def test_duplicate_relation_quarantined(self):
        r=report([candidate(11,'獣神化前'),candidate(12)],[relationship(11,12),relationship(11,12)])
        self.assertEqual(r['candidateReview'][0]['recognitionTargets'],[])
        self.assertEqual(len(r['relationshipIssues']),2)

    def test_combined_stats_are_not_raw(self):
        r=report([candidate(12,statsWithTasu={'Lv120':{'hp':1,'attack':2,'speed':3}})])
        self.assertIn('totals_without_raw_tasu',r['candidateReview'][0]['detailCompatibility'])
        self.assertIn('total_without_raw_Lv120',r['candidateReview'][0]['detailCompatibility'])

    def test_image_conflict_preserves_existing_bytes(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            old=Path(d)/'previous'; new=Path(d)/'proposed'
            (old/'0000').mkdir(parents=True);new.mkdir()
            original=old/'0000'/'10.webp';proposed=new/'10.png'
            Image.new('RGB',(60,60),'blue').save(original)
            Image.new('RGB',(120,120),'red').save(proposed)
            before=original.read_bytes()
            r=report([candidate(10)],old_icons=old,proposed_icons=new)
            icon=r['candidateReview'][0]['icon']
            self.assertEqual(icon['state'],'different_icon_preserve_existing')
            self.assertEqual(icon['existing']['width'],60)
            self.assertEqual(icon['proposed']['width'],120)
            self.assertEqual(before,original.read_bytes())

    def test_invalid_icon_never_becomes_verified(self):
        with tempfile.TemporaryDirectory() as d:
            new=Path(d);(new/'11.png').write_text('not an image')
            r=report([candidate(11)],proposed_icons=new)
            self.assertEqual(r['candidateReview'][0]['icon']['state'],'invalid_icon')

    def test_request_and_inputs_immutable(self):
        rows=[candidate(10),candidate(12)];old=[existing(10)]
        before=copy.deepcopy((rows,old));report(rows,previous=old)
        self.assertEqual(before,(rows,old))

if __name__=='__main__':
    unittest.main()
