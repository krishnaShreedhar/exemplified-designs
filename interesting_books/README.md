# Interesting Books

## Why do i want to build this app
Sunnyvale library sells books donated by other readers. These are mostly in great condition and are priced generously at 
about 1/3rd price lower than retail. This circulates books amongst readers while creating a great donation opportunity. 
Whenever I visit the library, I'm happy to see so many books at sale, and want to buy the best, but due to time constraints I may not be able to select
the best book available to buy based on my preferences to build my home library or reading list. I simply want to take a 
few pictures of all the books available and select 1 or 2 based book reviews and other interesting conditions.
And, alongside showcasing my AIML system design and large-scale SWE skillsets, I want to build an interesting app to solve 
my usecase at scale. And, if someone else wants to use it, i want to make it available with anonymity, integrity,and privacy by design.


## initial usecases

This project is an API endpoint for a mobile/web app that serves the following features:

1. get_the_next_best_book -- Given an image of books on shelf, returns the best book to read based on your previous
   preference configuration that is collaboratively set using personal inputs/intelligent conversations
2. Rest all are the supporting features
    1. Create a DB of books to read -- a personalized reading list
        1. A table to store books metadata --
            1. id, book name, author,
            2. good reads (rating, num_people),
            3. amazon (rating, num_people),
            4. 1 liner praise, 1 line summary, genre
            5. reviewed by another authors
        2. A table to store personalized list of reading recommendations
        3. An index to sort again
        4. An index to store preference config/conditions
        5. other tables
    2. Create APIs to get, set, update, delete data
3. Create an agent to gather reading memories, create an engaging conversation, recommend books
4. Create an orchestrator for data engineering
    1. process images using computer vision + OCR models from hugging face
    2. pipeline to reliably fill in missing data
    3. kafka based request processing for new requests
5. scaling
    1. kubernetes deployment
    2. IaC config
6. A simple web app to upload image and get recommendation
    1. browse books metadata gathered from the image and DB
    2. a simple mobile friendly app or interface
7. Other system requirements
    1. app health
    2. resources consumed
    3. logging
    4. profiling
    5. analytics