# SPDX-License-Identifier: Apache-2.0
"""Analytic two-clock fixture for the VCD integrator and reporting checks."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import activity12 as a
from power12 import annotation,energy
from work12 import CLOCK_PS

# At t=16666 the falling edge starts the first retained clock, then a rising edge
# at t=24999. The falling edge at t=33332 belongs to the following interval.
VCD='''$timescale 1ps $end
$scope module tb_power12 $end
$scope module dut $end
$var wire 1 ! clk $end
$var wire 1 " rst_n $end
$var wire 1 # ena $end
$var wire 8 $ ui_in [7:0] $end
$var wire 1 % data $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
1"
1#
b1 $
1%
$end
#8333
1!
#16666
0!
b10000000 $
#19000
0%
#24999
1!
#33332
0!
1%
#41665
1!
#49998
0!
'''
W=[dict(name=name,start=i,stop=i+1,cycles=1,duration_ps=CLOCK_PS)
   for i,name in enumerate(('a','b'),1)]

class Boundaries(unittest.TestCase):
    def read(self,text):
        with tempfile.TemporaryDirectory() as temp, patch.object(a,'PORTS',{'clk','rst_n','ena'}),patch.object(a,'NETS',12):
            src=Path(temp)/'test.vcd'
            src.write_text(text)
            a.extract(src,W,src.parent)
            return [a.read_activity(src.parent/(w['name']+'.csv.gz'),w)[0] for w in W]

    def test_integral(self):
        x,y=self.read(VCD)
        self.assertEqual(x['data'],(1,2335))
        self.assertEqual(y['data'],(1,16665))
        self.assertEqual(x['ui_in[7]'],(1,16665))
        self.assertEqual(x['ui_in[0]'],(1,1))
        self.assertEqual(y['ui_in[7]'],(0,16666))
        self.assertEqual(y['ui_in[0]'],(0,0))
        self.assertEqual(x['clk'],(2,8333))
        self.assertEqual(y['clk'],x['clk'])

    def test_invalid_traces(self):
        for s in [VCD.replace('0%','x%'),VCD.replace('b1 $','bz $'),VCD.replace('1ps','1ns'),
                  VCD.partition('#49998')[0],VCD.replace('#24999\n1!','#24999\n0!')]:
            with self.subTest(fragment=s[-40:]), self.assertRaises(ValueError):
                self.read(s)

    def test_unexpected_open_output(self):
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/'pins'
            text='saif 67060\nunannotated 9\n'+''.join(
                f' clkload{i}/'+('X' if i<7 else 'Y')+'\n' for i in range(9))
            f.write_text(text)
            self.assertEqual(annotation(f),67060)
            f.write_text(text.replace('clkload7/Y','_25701_/Q'))
            with self.assertRaises(ValueError): annotation(f)

    def test_energy(self):
        self.assertEqual(energy(20,2_000_000,8),(40,5))
        self.assertEqual(energy(20,2_000_000,0),(40,''))

if __name__=='__main__': unittest.main()
