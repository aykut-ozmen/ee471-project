# Project feedback: raw notes (transcribed 10 Dec 2026)

Notes kept word for word as typed. "Feedback for me" is about my tool. The Peer sections are notes on other projects, and they also include feedback those peers got from the professor. Attribute a point to the professor only where the text says so.

## A. Feedback for me

1. It has to show bus voltage limit violations (color coded, alarm, etc.)
2. It should show solution time (or convergence time?) The performance vs. accuracy matter is important for large networks and we'll most likely have a large case for the final demo
3. It should use a sparse library to make it faster, which would be useful for large networks
4. What happens when one tries to add e.g. two nonexistant buses --> alerts, etc.?
5. We might see an error when the inputted voltage magnitude is not appropriate
6. It should supply lots of errors and alerts

## Peer 1 Feedback & Liked Aspects

* Voltage limit violations
* Convergence graph (graph is not a must but the numbers could be useful)
* CONVERGED/NOT CONVERGED note, #iterations, time, max. mismatch on the bottom left
* Q limit
* Default tolerance could be 1e-6 pu
* LU factorisation is useless as long as we do not use a sparse library (e.g. 354 ms is too much for IEEE300). Try and see
* Voltage magnitude/angle result graph
* Location/zone analysis (the professor and the assistant will take a look on the matter), e.g. somehow grouping certain buses depending on certain extra provided data
* One has to be able to change the slack bus (What happens when we disconnect the network from the external grid?) One has to be able to make another bus slack.
* What happens when there are two slack buses? What does the app do? Which slack will be the reference? ENTSO-E uses something like this, for instance. + If the graph is unconnected, every graph needs a slack. It can display a warning when there are more than two slacks but one should be able to run it anyway.
* "Two slacks / Disconnected graph / No PV

(This last bullet ends here in the original notes.)

## Peer 2

* The ones exceeding the voltage limit should be shown red and be filterable. (Where are the voltage limits btw?)
* Branch loading (trf)
* Add, Delete, Enable/Disable
* I can and should add the analyses we made with Somayyeh Hoca on distribution networks. Do not let me forget this later on. We had awesome graphs analysing the IEEE31.
* Sparse library!
* Visualisation is important.
* It should be fast.
* It should solve disconnected graphs. (It can also display a warning in addition.) It is done with 2+ slacks.
* It should have a proper feedback structure. More the merrier.

## Peer 3

* Definitely add unconnected analysis.
* Could have a pop-up menu for bus edits (editing on-table might be better, I'm not sure yet.)
* Slack != Ext. Grid. What happens when there is more than one ext. grid (if happens) and how will that be modelled? Is it PV or PQ? For instance, Syria acts like PQ and Europe like PV as ext. grids for Turkey. The general PV/slack default doesn't seem okay.
* *** Non-slack ext. grids should be modelled as PQ at default. We should be able to convert other buses to slack. But they should be converted to PV or slack, too.
* Do we mean physical generators or PV buses when we write Generator on the table? It could be written like generator (PV buses) maybe. (Physical generators on the given Excel/JSON).
* Creating your own case on the GUI and being able to extract as Excel or JSON files.
* Disconnected!
* Load angle setting?
* Being able to add a physical generator as a PQ bus (?) (We should be able to do that)

## Peer 4

* In Service tick and untick: The bus stays but load etc. are disconnected when a bus is unticked?
* Q limits --> Converts the PV exceeding the Q limit to PQ (and then PV again after a certain condition, too?)
* Green CONVERGED note, red NC note
* Displaying lowest/highest |V|
* What happens to connected elements whne we try to delete or deactivate a bus? Should delete all maybe?
* Saves a report.
* Opens both JSON and Excel. Excel's not mandatory.
* Includes a messages screen (?)
* Voltage profiles --> This menu has to stay blank when the solution does not converge.
* Solver time: 20ms for IEEE300 with sparse library

## Peer 5

* This is a situational awareness tool.
* It would be nice to be able to see the voltage data on points/nodes one by one on the voltage profile plot.
* Gen/Load --> physical or PV/PQ bus?
* Nice visuals would be nice for the final demo. It'll take 4-5 hours. Presentation at the end. It would be very nice to have saveable/extractable plots for the presentation, etc.
* There will be no time to add new functionalities during the demo.
* Solution with groups of two (two solver apps, too) and individual presentations

------

* Maliyet, yatırım vs. detayları gerekcek final demo için --> Analizler --> Yatırım kararı mı vs. planlama problemleri
* There will be no unique answer for the given design problem at the final demo
* What will the effect of our own tool be? Kind of try selling our software
* We'll need to compare tools when groups are announced.

## Peer 6

* The bus type should definitely be changeable. For instance the difference between a working and non-working dam.
* Taking out of service.
* In Service ticks are nice. Also, let's say we unticked a PV bus, that bus becomes PQ (how though?)
* In Service: Are all connected elements gone/deactivated when a bus is taken out of service. Is the entire substation is gone? Which approach would be handier?
* Enabling/disabling lines. It can warn (and/or take out of service) any unconnected bus. etc.

## Peer 7

* The flat start issue? The professor wasn't that much interested. (What exactly?)
* Voltage status: Write those as over/undervoltage
* Toggle in service --> lines (acts like a circuit breaker)
* Islanding detection
* A messages screen?
* Full screen, half screen etc. compatibility

-------
Further details on the final demo:

* There are more issues other than long-term planning
* Visuals are important.
* Don't say "I don't know" about things you didn't do, say "I didn't"
* Competitiveness is important
* Think of it as two competing firms working on a common job
* Evaluation and presentations are individual
